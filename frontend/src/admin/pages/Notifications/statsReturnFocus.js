let visitedRecords = false

export function markRecordsVisit() {
  visitedRecords = true
}

export function consumeRecordsReturn(forwardPath, recordsPath) {
  const shouldRestore = visitedRecords && forwardPath === recordsPath
  visitedRecords = false
  return shouldRestore
}
