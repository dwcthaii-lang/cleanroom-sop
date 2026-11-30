import { useEffect, useState } from "react";
import Library from "./pages/Library";
import Workspace from "./pages/Workspace";
import Settings from "./pages/Settings";

function useHash() {
  const [h, setH] = useState(location.hash.slice(1) || "/");
  useEffect(() => {
    const f = () => setH(location.hash.slice(1) || "/");
    addEventListener("hashchange", f);
    return () => removeEventListener("hashchange", f);
  }, []);
  return h;
}

export default function App() {
  const route = useHash();
  const m = route.match(/^\/v\/([\w-]+)/);
  return (
    <div className="app">
      <header className="topbar">
        <a href="#/" className="brand"><span className="dot" />SOP Phòng sạch</a>
        <nav>
          <a href="#/" className={route === "/" ? "active" : ""}>Thư viện video</a>
          <a href="#/settings" className={route === "/settings" ? "active" : ""}>Cài đặt</a>
        </nav>
      </header>
      {m ? <Workspace vid={m[1]} key={m[1]} /> : route === "/settings" ? <Settings /> : <Library />}
    </div>
  );
}
