/**
 * Keeps a screen's results with the record they belong to.
 *
 * A screen shows one record at a time (a quote, an approval request). Opening another record,
 * or a finished action for a record no longer shown, must not put one record's lines, export
 * text or messages under another. Dependency-free so it can be unit tested with `node --test`.
 */
export interface RecordSelection {
  /**
   * Start loading a record to show. The result stays true until another load starts or
   * another record is shown.
   */
  begin(): () => boolean;
  /** Note the record now on screen; loads started earlier are out of date. */
  show(id: string): void;
  /** Show no record; loads started earlier are out of date. */
  clear(): void;
  /** Whether this record is the one on screen. */
  isShown(id: string): boolean;
}

export function createRecordSelection(): RecordSelection {
  let latest = 0;
  let shown: string | null = null;
  return {
    begin() {
      const request = ++latest;
      return () => request === latest;
    },
    show(id) {
      latest += 1;
      shown = id;
    },
    clear() {
      latest += 1;
      shown = null;
    },
    isShown(id) {
      return id !== "" && id === shown;
    },
  };
}

/** A message about a record no longer on screen names that record, so it is not misread. */
export function messageFor(selection: RecordSelection, id: string, label: string, text: string): string {
  return selection.isShown(id) ? text : `${label} ${id.slice(0, 8)}: ${text}`;
}
