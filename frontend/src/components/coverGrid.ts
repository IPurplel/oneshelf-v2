/** The cover grid of every screen that shows works as covers. `auto-fill` keeps the size of a cover steady: the window decides
 * how many fit, so the shelf, a collection and Discover look alike, and a wide desktop is filled with books. */
export const COVER_GRID_COLUMNS =
  'sm:grid-cols-[repeat(auto-fill,minmax(8.25rem,1fr))] lg:grid-cols-[repeat(auto-fill,minmax(9.5rem,1fr))] xl:grid-cols-[repeat(auto-fill,minmax(11rem,1fr))]';
/** A shelf of BookTiles (DESIGN §13). */
export const COVER_GRID = `m-0 grid list-none grid-cols-3 large-text:grid-cols-2 gap-x-3 gap-y-7 p-0 pt-1 sm:gap-x-4 lg:gap-x-6 lg:gap-y-10 ${COVER_GRID_COLUMNS}`;
/** One row that scrolls sideways, past the page's padding to the edge, so a cover is cut there and says there is more. On a
 * desktop its arrows (RowArrows) move it. Each item: COVER_ROW_ITEM. */
export const COVER_ROW =
  'm-0 -mx-4 flex list-none snap-x snap-proximity scroll-px-4 gap-3 overflow-x-auto p-0 px-4 pt-1 [scrollbar-width:none] md:-mx-5 md:scroll-px-5 md:px-5 lg:-mx-8 lg:scroll-px-8 lg:gap-6 lg:px-8';
export const COVER_ROW_ITEM = 'w-28 shrink-0 snap-start sm:w-32 lg:w-38 xl:w-44';
