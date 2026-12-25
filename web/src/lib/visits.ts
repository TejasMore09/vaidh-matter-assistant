/** How far the matter had got at this person's last visit, kept in this browser only. It stays the
 *  same while the tab is open, so reading the page again does not lose the news. */
export function lastVisit(key: string, now: number): number | null {
  const name = `vaidh.seen.${key}`;
  let before = sessionStorage.getItem(name);
  if (before === null) {
    before = localStorage.getItem(name) ?? "";
    sessionStorage.setItem(name, before);
  }
  localStorage.setItem(name, String(now));
  return before === "" ? null : Number(before);
}
