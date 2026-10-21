// 浏览器只确认已触发下载；不推断用户是否实际保存到磁盘。
export function createBrowserDownload() {
  const pending = new Map<string, ReturnType<typeof setTimeout>>()

  function release(url: string): void {
    const timer = pending.get(url)
    if (timer === undefined) return
    clearTimeout(timer)
    pending.delete(url)
    URL.revokeObjectURL(url)
  }

  function start(blob: Blob, filename: string): void {
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = filename
    // 每个 URL 单独清理，旧下载的计时器不能释放新的下载 URL。
    pending.set(url, setTimeout(() => release(url), 10_000))
    try {
      document.body.appendChild(anchor)
      anchor.click()
    } catch (error) {
      release(url)
      throw error
    } finally {
      anchor.remove()
    }
  }

  function dispose(): void {
    for (const url of pending.keys()) release(url)
  }

  return { start, dispose }
}
