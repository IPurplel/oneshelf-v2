import axe from 'axe-core';

/** Runs axe on an element and returns readable violations. jsdom has no layout, so colour contrast is covered by tokens.test.ts instead. */
export async function axeViolations(container: Element): Promise<string[]> {
  const result = await axe.run(container, {
    rules: { 'color-contrast': { enabled: false }, region: { enabled: false } },
  });
  return result.violations.map(
    (v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(' ')).join(', ')})`,
  );
}
