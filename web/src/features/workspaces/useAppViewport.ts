import { useEffect } from "react";

/** Follow the visible content area when browser chrome or the software keyboard changes. */
export function useAppViewport() {
  useEffect(() => {
    const viewport = window.visualViewport;
    const resize = () => {
      // Browser zoom must retain its normal document magnification and panning behavior.
      const height = viewport && viewport.scale === 1 ? Math.min(window.innerHeight, viewport.height) : window.innerHeight;
      if (height > 0) document.documentElement.style.setProperty("--app-viewport-height", `${height}px`);
    };
    resize();
    window.addEventListener("resize", resize);
    viewport?.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("resize", resize);
      viewport?.removeEventListener("resize", resize);
      document.documentElement.style.removeProperty("--app-viewport-height");
    };
  }, []);
}
