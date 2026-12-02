import React, { useState } from "react";
import Operator from "./Operator.jsx";
import Dashboard from "./Dashboard.jsx";

export default function App() {
  const [tab, setTab] = useState(location.hash === "#dashboard" ? "dashboard" : "operator");
  const go = (t) => { setTab(t); location.hash = t; };
  return (
    <div className="app">
      <header className="top">
        <img src="/logo.svg" alt="" width="32" height="32" />
        <div className="brand">
          <strong>SOP Saathi</strong>
          <span>Voice copilot · Line 3 · Team Harshilens</span>
        </div>
        <nav aria-label="Views">
          <button className={tab === "operator" ? "tab on" : "tab"} onClick={() => go("operator")}>Operator</button>
          <button className={tab === "dashboard" ? "tab on" : "tab"} onClick={() => go("dashboard")}>Supervisor</button>
        </nav>
      </header>
      {tab === "operator" ? <Operator /> : <Dashboard />}
    </div>
  );
}
