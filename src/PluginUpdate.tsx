import { ButtonItem, PanelSection, PanelSectionRow } from "@decky/ui";
import { fetchNoCors } from "@decky/api";
import { useState } from "react";
import { version as installed } from "../package.json";
import { t } from "./i18n";
import { isNewer, readTestVersion } from "./testVersion";

const LATEST_URL = "https://github.com/akrueger90/lutris-update-checker/releases/download/test/latest.json";
const PLUGIN_NAME = "Lutris Update Checker";
const INSTALL_TYPE_UPDATE = 2;

/** Decky's own connection to its backend. Not part of its plugin API, so it may be missing. */
type DeckyBackend = { call(route: string, ...args: unknown[]): Promise<void> };

/** Looks for a newer test version of this plugin and has Decky ask whether to install it. */
export function PluginUpdate({ busy }: { busy: boolean }) {
  const [looking, setLooking] = useState(false);
  const [status, setStatus] = useState("");

  const update = async () => {
    setLooking(true);
    setStatus("");
    try {
      const response = await fetchNoCors(LATEST_URL);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const latest = readTestVersion(await response.json());
      if (!isNewer(latest.version, installed)) {
        setStatus(t("This is the newest test version."));
        return;
      }
      const backend = (window as unknown as { DeckyBackend?: DeckyBackend }).DeckyBackend;
      if (!backend) throw new Error("DeckyBackend");
      await backend.call(
        "utilities/install_plugin",
        latest.artifact, PLUGIN_NAME, latest.version, latest.sha256, INSTALL_TYPE_UPDATE,
      );
    } catch (e) {
      setStatus(`${t("Could not update")}: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setLooking(false);
    }
  };

  return (
    <PanelSection title={t("Test version")}>
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={update} disabled={looking || busy} description={status || installed}>
          {looking ? t("Checking…") : t("Update plugin")}
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
}
