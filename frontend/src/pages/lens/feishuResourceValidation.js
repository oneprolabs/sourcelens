/** Keep access checks isolated by connection and URL, including late replies. */
export function createFeishuResourceValidation(onChange, delay = 350) {
  let connection = ''
  let urls = []
  const entries = new Map()

  function publish() {
    const seen = new Set()
    const resources = urls.map((url) => {
      const duplicate = url && seen.has(url)
      seen.add(url)
      return {
        url,
        status: duplicate ? 'failed' : entries.get(url)?.status || '',
        duplicate: Boolean(duplicate),
        failure: duplicate ? undefined : entries.get(url)?.failure
      }
    })
    onChange({
      status:
        resources.length && resources.every((item) => item.status === 'success')
          ? 'success'
          : 'pending',
      details: { connection_uuid: connection, resources }
    })
  }

  function reset() {
    for (const entry of entries.values()) clearTimeout(entry.timer)
    entries.clear()
    connection = ''
    urls = []
  }

  function update(nextConnection, values, validate) {
    if (connection !== nextConnection) reset()
    connection = nextConnection
    urls = (values || []).map((value) => String(value || '').trim())
    for (const [url, entry] of entries) {
      if (!urls.includes(url)) {
        clearTimeout(entry.timer)
        entries.delete(url)
      }
    }
    for (const url of urls) {
      if (!connection || !url || entries.has(url)) continue
      const entry = { status: 'checking', timer: null }
      entries.set(url, entry)
      entry.timer = setTimeout(async () => {
        try {
          const result = await validate(url)
          entry.status = result?.valid === true ? 'success' : 'failed'
          if (entry.status === 'failed') entry.failure = result
        } catch (error) {
          entry.failure = error?.response?.data
          entry.status = 'failed'
        }
        if (entries.get(url) === entry) publish()
      }, delay)
    }
    publish()
  }

  return { update, reset }
}
