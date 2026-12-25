import type { Page } from "@playwright/test";

/** IDs, snake_case and lowercase names in the text a person actually reads. */
export const raw = (page: Page) =>
  page.evaluate(() => {
    const clone = document.querySelector("main")!;
    const skip = "pre, code, table.font-mono, [aria-label^='Text of'], .font-serif";
    const walker = document.createTreeWalker(clone, NodeFilter.SHOW_TEXT);
    const found = new Set<string>();
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const parent = node.parentElement!;
      if (parent.closest(skip) || !parent.checkVisibility()) continue;
      const hits = node.textContent!.match(
        /\b(act-[0-9a-f]{6,}|sc-[0-9a-f]{8,}|AP-[A-Z]-\d+|followup[-:][\w-]+|matter-[a-z]-[a-z-]+|O\d\/[\w/#-]+|[a-z]+_[a-z_]+|nisha|arjun|meera|kavya|farah)\b/g,
      );
      hits?.forEach((hit) => found.add(`${hit} in "${node!.textContent!.replace(/\s+/g, " ").slice(Math.max(0, node!.textContent!.indexOf(hit) - 60), node!.textContent!.indexOf(hit) + 60)}"`));
    }
    return [...found];
  });
