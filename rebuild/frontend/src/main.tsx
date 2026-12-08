import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import Admin from "./admin";
import DiagnosisPage from "./diagnosis";
import "./style.css";

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");

const pages: Record<string, React.ReactNode> = {
  "/admin": <Admin />,
  "/scheduling/diagnosis": <DiagnosisPage />,
};

createRoot(root).render(
  <StrictMode>{pages[window.location.pathname] ?? <App />}</StrictMode>,
);
