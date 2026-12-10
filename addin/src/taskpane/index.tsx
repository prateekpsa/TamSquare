// Entry point for the shared runtime: one page (taskpane.html) hosts both the custom functions and
// the React task pane, so the in-memory session in src/auth/session.ts is shared between them.

import { createRoot } from "react-dom/client";
// custom-functions-metadata-plugin appends the CustomFunctions.associate(...) calls to this module.
import "../functions/functions";
import { App } from "./App";

Office.onReady(() => {
  const container = document.getElementById("root");
  if (container) createRoot(container).render(<App />);
});
