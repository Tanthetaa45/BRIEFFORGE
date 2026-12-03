/*
 * WHAT THIS FILE IS FOR
 *   Theme types, the storage key, and the inline script that sets the theme before first paint.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Imported by app/layout.tsx (the script) and lib/theme-context.tsx.
 *
 * ON THE FRONTEND
 *   No flash of the wrong theme on load.
 */
export type ThemePreference = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";

export const THEME_STORAGE_KEY = "briefforge.theme";

/**
 * Minimal synchronous script injected into <head> so the resolved theme class
 * is applied to <html> before first paint (preventing FOUC).
 */
export const THEME_INIT_SCRIPT = `(function(){try{var k=${JSON.stringify(THEME_STORAGE_KEY)};var t=window.localStorage.getItem(k);var d=t==="dark"||(t==="system"&&window.matchMedia("(prefers-color-scheme: dark)").matches)||(t!=="light"&&t!=="system");document.documentElement.classList.toggle("dark",d);}catch(e){}})();`;
