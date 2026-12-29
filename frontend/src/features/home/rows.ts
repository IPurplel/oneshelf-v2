/** Home's sideways rows. Unlike COVER_ROW_ITEM's fixed widths, an item is a share of the row, so the cut edge either shows a
 * useful part of the next cover (touch: a third of it says "swipe") or none of it (a desktop has arrows): the gap there is
 * the page's padding, so the next one starts exactly at the window's edge. */
export const HOME_ROW =
  'm-0 -mx-4 flex list-none snap-x snap-proximity scroll-px-4 gap-3 overflow-x-auto p-0 px-4 pt-1 [scrollbar-width:none] md:-mx-5 md:scroll-px-5 md:gap-5 md:px-5 lg:-mx-8 lg:scroll-px-8 lg:gap-8 lg:px-8';
export const HOME_ROW_ITEM =
  'w-[calc((100%-2.25rem)/3.35)] shrink-0 snap-start sm:w-32 lg:w-[calc((100%-8rem)/5)] xl:w-[calc((100%-12rem)/7)] 2xl:w-[calc((100%-14rem)/8)]';
/** Continue reading on a desktop: cover and words side by side, so fewer to a row. */
export const SPOT_ITEM =
  'w-[calc((100%-1.25rem)/2)] shrink-0 snap-start lg:w-[calc((100%-4rem)/3)] xl:w-[calc((100%-6rem)/4)] 2xl:w-[calc((100%-8rem)/5)]';
