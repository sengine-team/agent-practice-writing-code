export const retryCount = (value: string | undefined): number => {
  if (value === undefined || !/^(?:0|[1-9]\d*)$/u.test(value)) {
    throw new Error("VITE_RETRY_COUNT_INVALID");
  }
  return Number(value);
};
