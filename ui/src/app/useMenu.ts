import { useState } from "react";

const COLLAPSED = "menu-collapsed";

/** Whether the side menu shows only icons. The choice stays on this computer. */
export function useMenu() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSED) === "yes");
  const toggle = () => {
    localStorage.setItem(COLLAPSED, collapsed ? "no" : "yes");
    setCollapsed(!collapsed);
  };
  return { collapsed, toggle };
}
