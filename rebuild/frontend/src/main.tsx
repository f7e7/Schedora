import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import Admin from "./admin";
import Dashboard from "./dashboard";
import DiagnosisPage from "./diagnosis";
import PartialPlanning from "./partial-planning";
import GovernanceWorkspace from "./governance-workspace";
import PublicationWorkspace from "./publication-workspace";
import ReportWorkspace from "./report-workspace";
import ScenarioWorkspace from "./scenario-workspace";
import TimetableEditor from "./timetable-editor";
import { localizeNativeValidation } from "./locale";
import "./style.css";

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");
localizeNativeValidation();

const pages: Record<string, React.ReactNode> = {
  "/dashboard": <Dashboard />,
  "/admin": <Admin />,
  "/scheduling/diagnosis": <DiagnosisPage />,
  "/scheduling/partial-planning": <PartialPlanning />,
  "/scheduling/editor": <TimetableEditor />,
  "/scheduling/scenarios": <ScenarioWorkspace />,
  "/scheduling/governance": <GovernanceWorkspace />,
  "/scheduling/publication": <PublicationWorkspace />,
  "/scheduling/reports": <ReportWorkspace />,
};

createRoot(root).render(
  <StrictMode>
    <a className="skip-link" href="#main-content">
      رفتن به محتوای اصلی
    </a>
    {pages[window.location.pathname] ?? <App />}
  </StrictMode>,
);
