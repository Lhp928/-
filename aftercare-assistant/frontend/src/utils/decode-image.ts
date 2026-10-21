/** 可取消的图片解码；调用方负责 object URL 的所有权。 */
export function decodeImage(url: string, signal: AbortSignal): Promise<boolean> {
  return new Promise(resolve => {
    const image = new Image()
    const finish = (ok: boolean) => {
      image.onload = image.onerror = null
      signal.removeEventListener('abort', abort)
      if (!ok) image.removeAttribute('src')
      resolve(ok)
    }
    const abort = () => finish(false)
    if (signal.aborted) { finish(false); return }
    image.onload = () => finish(true)
    image.onerror = () => finish(false)
    signal.addEventListener('abort', abort, { once: true })
    image.src = url
  })
}
