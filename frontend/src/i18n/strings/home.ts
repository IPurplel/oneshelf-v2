// Filled in by the package that owns this area. `ar` is typed against `en`: a missing key is a type error.
export const en = {} as const;
export const ar: { [K in keyof typeof en]: string } = {};
