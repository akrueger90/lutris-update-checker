import { ButtonItem, ConfirmModal, DropdownItem, PanelSection, PanelSectionRow, showModal, staticClasses } from "@decky/ui";
import { addEventListener, callable, definePlugin, removeEventListener, toaster } from "@decky/api";
import { useEffect, useState } from "react";
import { FaBell } from "react-icons/fa";
import { t } from "./i18n";
import { PluginUpdate } from "./PluginUpdate";

interface Result {
  status: "update" | "maybe" | "current" | "unknown";
  source: "steam" | "gog" | null;
  installed: string | null;
  files_date: number;
  latest?: string | null;
  latest_date?: number | null;
  notes?: { title: string; date: number } | null;
  steam_name?: string | null;
  dlcs?: string[];
  dlc_count?: number;
}
interface Game {
  key: string;
  name: string;
  steam_id?: number | null;
  candidates?: { id: number; name: string }[];
  ignored?: boolean;
  result?: Result;
}
interface Overview { problem?: string; checking: boolean; error: string; progress: { done?: number; total?: number; name?: string }; last_check: number; games: Game[] }
interface News { key: string; name: string; kind: "update" | "dlc"; text: string }

const getOverview = callable<[], Overview>("get_overview");
const startCheck = callable<[], void>("start_check");
const takeNews = callable<[], News[]>("take_news");
const confirmCurrent = callable<[string], void>("confirm_current");
const setIgnored = callable<[string, boolean], void>("set_ignored");
const setSteamId = callable<[string, number], void>("set_steam_id");

/** What the background service wrote down while it started, for when it doesn't answer. */
async function startLog(): Promise<string> {
  try {
    const token = (window as unknown as { deckyAuthToken?: string }).deckyAuthToken ?? "";
    const response = await fetch("http://127.0.0.1:1337/plugins/Lutris%20Update%20Checker/data/start.log", {
      headers: { "X-Decky-Auth": token },
      cache: "no-store",
    });
    if (!response.ok) return `[start.log: HTTP ${response.status}]`;
    const log = (await response.text()).trim();
    // Python lists where it was with the innermost place first, a normal error has it last
    const stuck = log.search(/^(Timeout|Fatal Python error)/m);
    return `[${stuck < 0 ? log.slice(-900) : `${log.slice(0, 60)}… ${log.slice(stuck, stuck + 800)}`}]`;
  } catch (e) {
    return `[start.log: ${e}]`;
  }
}

const date = (seconds?: number | null) => (seconds ? new Date(seconds * 1000).toLocaleDateString() : "?");

function toast(title: string, body: string) {
  toaster.toast({ title, body, icon: <FaBell />, duration: 8000 });
}

async function notify() {
  const news = await takeNews();
  // The first check may find a lot at once
  if (news.length > 4) {
    const names = [...new Set(news.map((n) => n.name))];
    toast(t("News for {n} games").replace("{n}", String(names.length)), names.join(", "));
    return;
  }
  for (const n of news) toast(n.kind === "dlc" ? t("New DLC") : t("Update available"), n.text ? `${n.name}: ${n.text}` : n.name);
}

function describe({ result: r }: Game): string {
  if (!r) return t("Not checked yet");
  if (!r.source) return t("Not found on Steam. Choose the game yourself.");
  const lines = [
    `${t("Installed")}: ${r.installed ? `${r.installed}, ` : ""}${t("files from")} ${date(r.files_date)}`,
    `${r.source === "gog" ? "GOG" : "Steam"}: ${r.latest ? `${r.latest}, ` : ""}${t("build from")} ${date(r.latest_date)}`,
  ];
  if (r.notes) lines.push(`${t("Latest patch notes")}: ${r.notes.title} (${date(r.notes.date)})`);
  if (r.status === "maybe") lines.push(t("The program is much older than the build on Steam. Better have a look."));
  if (r.dlcs?.length) lines.push(`${t("DLCs not installed")}: ${r.dlcs.join(", ")}`);
  if (r.dlc_count) lines.push(`${t("DLCs on Steam")}: ${r.dlc_count}`);
  return lines.join("\n");
}

function GameDialog({ game, changed, closeModal }: { game: Game; changed: () => void; closeModal?: () => void }) {
  const run = (action: Promise<void>) => action.then(changed).finally(() => closeModal?.());
  const { result } = game;
  return (
    <ConfirmModal strTitle={game.name} bAlertDialog strOKButtonText={t("Close")} onOK={closeModal} onCancel={closeModal}>
      <div style={{ whiteSpace: "pre-line", marginBottom: 12 }}>{describe(game)}</div>
      {result?.source === "steam" && result.status !== "current" && result.status !== "unknown" && (
        <ButtonItem layout="below" onClick={() => run(confirmCurrent(game.key))}>{t("I have the newest version")}</ButtonItem>
      )}
      {!!game.candidates?.length && result?.source !== "gog" && (
        <DropdownItem
          label={t("Game on Steam")}
          rgOptions={game.candidates.map((c) => ({ data: c.id, label: c.name }))}
          selectedOption={game.steam_id}
          onChange={(o) => run(setSteamId(game.key, o.data))}
        />
      )}
      <ButtonItem layout="below" onClick={() => run(setIgnored(game.key, !game.ignored))}>
        {game.ignored ? t("Check this game again") : t("Don't check this game")}
      </ButtonItem>
    </ConfirmModal>
  );
}

const GROUPS: [string, (g: Game) => boolean][] = [
  ["Update available", (g) => !g.ignored && g.result?.status === "update"],
  ["Maybe outdated", (g) => !g.ignored && g.result?.status === "maybe"],
  ["Not assigned", (g) => !g.ignored && (!g.result || g.result.status === "unknown")],
  ["Up to date", (g) => !g.ignored && g.result?.status === "current"],
  ["Not checked", (g) => !!g.ignored],
];

function Panel() {
  const [data, setData] = useState<Overview | null>(null);
  const [failed, setFailed] = useState("");
  const load = () => {
    // A backend that has crashed never answers
    const silence = new Promise<never>((_, reject) => setTimeout(async () => reject(`${await startLog()} ${t("Decky didn't start the plugin's background service, or it has crashed. Restart the device once.")}`), 15000));
    Promise.race([getOverview(), silence]).then(
      (d) => { setData(d.problem ? null : d); setFailed(d.problem ?? ""); },
      (e) => { setData(null); setFailed(e instanceof Error ? e.message : String(e)); },
    );
  };
  useEffect(() => {
    load();
    addEventListener("game_checked", load);
    addEventListener("check_finished", load);
    return () => {
      removeEventListener("game_checked", load);
      removeEventListener("check_finished", load);
    };
  }, []);

  const check = async () => {
    setData((d) => d && { ...d, checking: true, progress: {} });
    await startCheck();
  };
  const { done = 0, total, name } = data?.progress ?? {};
  let label = t("Check now");
  let hint = data?.last_check ? `${t("Last check")}: ${new Date(data.last_check * 1000).toLocaleString()}` : "";
  if (failed) {
    label = t("Try again");
    hint = `${t("The game list can't be loaded")}: ${failed}`;
  } else if (!data) {
    label = t("Loading games…");
  } else if (data.checking) {
    label = total ? `${t("Checking…")} ${done + 1}/${total}` : t("Checking…");
    hint = `${name ? `${name}. ` : ""}${t("With many games this takes a few minutes.")}`;
  } else if (data.error) {
    hint = `${t("Not all games could be checked")}: ${data.error}`;
  } else if (!data.games.length) {
    hint = t("No Windows games found in Lutris.");
  }

  return (
    <>
      <PanelSection>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={failed ? load : check} disabled={!failed && (!data || data.checking)} description={hint}>
            {label}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
      {data && GROUPS.map(([title, belongs]) => {
        const games = data.games.filter(belongs);
        return games.length > 0 && (
          <PanelSection key={title} title={`${t(title)} (${games.length})`}>
            {games.map((game) => (
              <PanelSectionRow key={game.key}>
                <ButtonItem
                  layout="below"
                  description={game.result?.status === "update" ? `${date(game.result.files_date)} → ${date(game.result.latest_date)}` : undefined}
                  onClick={() => showModal(<GameDialog game={game} changed={load} />)}
                >
                  {game.name}
                </ButtonItem>
              </PanelSectionRow>
            ))}
          </PanelSection>
        );
      })}
      <PluginUpdate />
    </>
  );
}

export default definePlugin(() => {
  const onChecked = () => { notify().catch((e) => console.error("Lutris Update Checker", e)); };
  addEventListener("check_finished", onChecked);
  onChecked(); // what was found while Steam's interface wasn't running
  return {
    name: "Lutris Update Checker",
    titleView: <div className={staticClasses.Title}>Lutris Update Checker</div>,
    content: <Panel />,
    icon: <FaBell />,
    onDismount: () => removeEventListener("check_finished", onChecked),
  };
});
