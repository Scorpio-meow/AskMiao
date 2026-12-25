export const changedFields = (next, current) => Object.fromEntries(
  Object.entries(next).filter(([field, value]) => JSON.stringify(value) !== JSON.stringify(current[field])),
);