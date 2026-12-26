/** The author under a cover: cut at its own end (a Latin name on an Arabic page too), kept to the page's side. */
export function Creator({ name }: { name: string }) {
  return (
    <span dir="auto" className="os-title block truncate">
      {name}
    </span>
  );
}
