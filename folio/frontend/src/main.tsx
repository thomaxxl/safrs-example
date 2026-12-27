import { createRoot } from "react-dom/client";
import { AdminContext, memoryStore } from "react-admin";
import { bootstrap } from "./dataProvider";
import { Workspace } from "./folio/resources";
import { FolioRuntime } from "./folio/runtime";
import { Komptine } from "./Komptine";
import "./folio/styles.css";
const root = createRoot(document.getElementById("root")!);
root.render(<p className="empty">Opening review workspace…</p>);
bootstrap()
  .then(({ dataProvider, schema }) =>
    root.render(
      <AdminContext dataProvider={dataProvider} store={memoryStore()}>
        <FolioRuntime.Provider value={{ mode: "playbook", Comparison: Komptine }}>
          <Workspace schema={schema} dirty={{ current: false }} />
        </FolioRuntime.Provider>
      </AdminContext>,
    ),
  )
  .catch(() =>
    root.render(
      <p role="alert" className="empty">
        Workspace unavailable. Reopen Folio from the local launcher.
      </p>,
    ),
  );
