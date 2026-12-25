import { createRoot } from "react-dom/client";
import { App } from "./App.tsx";
import "./styles/tokens.css";
import "./styles/app.css";
import "./styles/cockpit.css";
import "./styles/monitor.css";
import "./styles/playground.css";
import "./styles/stress.css";

// See app.css: after a mouse press no focus ring, until the keyboard is used to move.
addEventListener("pointerdown", () => { document.documentElement.dataset.mouse = ""; }, true);
addEventListener("keydown", (e) => { if (e.key === "Tab") delete document.documentElement.dataset.mouse; }, true);

createRoot(document.getElementById("root")!).render(<App />);
