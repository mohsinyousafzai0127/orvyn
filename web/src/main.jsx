// The starting point: find <div id="root"> in index.html and draw the <App /> component in it.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/space-grotesk"; // fonts are bundled, so the page works offline
import "@fontsource-variable/jetbrains-mono";
import App from "./App.jsx";
import "./App.css";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
  </StrictMode>
);
