import { ButtonItem, ConfirmModal, DropdownItem, PanelSection, PanelSectionRow, showModal, staticClasses } from "@decky/ui";
import { addEventListener, definePlugin, removeEventListener, toaster } from "@decky/api";
import { useEffect, useState } from "react";
import { FaBell } from "react-icons/fa";
import {
  confirmCurrent, getNews, getOverview, newsShown, setIgnored, setSteamId, startCheck, type Game, type Overview,
} from "./backend";
import { t } from "./i18n";
import { PluginUpdate } from "./PluginUpdate";

const date = (seconds?: number | null) => (seconds ? new Date(seconds * 1000).toLocaleDateString() : "?");

function toast(title: string, body: string) {
  toaster.toast({ title, body, icon: <FaBell />, duration: 8000 });
}

async function notify() {
  const news = await getNews();
  if (!news.length) return;
  newsShown(news.map((n) => n.id)).catch((e) => console.error("Lutris Update Checker", e));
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
    getOverview().then(
      (d) => { setData(d); setFailed(""); },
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

  const check = () => {
    setData((d) => d && { ...d, checking: true, progress: {} });
    startCheck().then(load, (e) => setFailed(e instanceof Error ? e.message : String(e)));
  };
  // The events may get lost as well
  const checking = !!data?.checking;
  useEffect(() => {
    if (!checking) return;
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [checking]);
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
