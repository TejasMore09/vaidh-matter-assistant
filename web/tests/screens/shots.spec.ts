import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { SCREENS } from "./screens";

for (const theme of ["light", "dark"] as const) {
  for (const screen of SCREENS) {
    test(`${screen.name} ${theme}`, async ({ page }) => {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.addInitScript((chosen) => localStorage.setItem("vaidh.theme", chosen), theme);
      await screen.open(page);
      await page.waitForTimeout(1500); // Let the change highlight fade.
      await page.screenshot({ path: `screenshots/${screen.name}-${theme}.png` });

      // WCAG 2 AA, contrast included.
      const found = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
      expect
        .soft(found.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 4).join(" | ")}`))
        .toEqual([]);

      // Nothing may be cut off sideways at the smallest supported width.
      await page.setViewportSize({ width: 1280, height: 800 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1280);
    });
  }
}
