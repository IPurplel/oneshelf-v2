/** The one cover grid (Home, shelf, collections, Discover): 3 columns on a phone, bigger covers on wider screens. */
export const COVER_GRID_COLUMNS =
  'grid-cols-[repeat(auto-fill,minmax(104px,1fr))] sm:grid-cols-[repeat(auto-fill,minmax(132px,1fr))] lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))] xl:grid-cols-[repeat(auto-fill,minmax(176px,1fr))]';

export const COVER_GRID = `m-0 grid list-none gap-x-3 gap-y-5 p-0 lg:gap-x-4 lg:gap-y-6 ${COVER_GRID_COLUMNS}`;
