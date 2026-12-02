export async function applyShareReviewBatch(
  rows,
  payload,
  update,
  shouldContinue = () => true
) {
  const result = { succeeded: [], failed: [], interrupted: false }

  for (const row of rows) {
    if (!shouldContinue()) {
      result.interrupted = true
      break
    }
    try {
      await update(row.uuid, {
        ...payload,
        expected_updated_at: row.updated_at
      })
      result.succeeded.push(row.uuid)
    } catch (error) {
      result.failed.push({ row, error })
    }
  }

  return result
}
