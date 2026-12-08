import { useEffect, useState } from 'react'
import QRCode from 'qrcode'

/** 纯前端二维码：把签到载荷文本编码为真实可扫的 QR（无后端图片依赖）。 */
export default function EventQr({ text, size = 168, caption }: { text: string; size?: number; caption?: string }) {
  const [url, setUrl] = useState<string>('')

  useEffect(() => {
    let alive = true
    if (!text) { setUrl(''); return }
    QRCode.toDataURL(text, { width: size * 2, margin: 1, errorCorrectionLevel: 'M' })
      .then((u) => { if (alive) setUrl(u) })
      .catch(() => { if (alive) setUrl('') })
    return () => { alive = false }
  }, [text, size])

  return (
    <div className="qr-box">
      {url
        ? <img src={url} width={size} height={size} alt="签到二维码" className="qr-img" />
        : <div className="qr-loading" style={{ width: size, height: size }}>二维码生成中…</div>}
      {caption && <div className="small-text muted qr-caption">{caption}</div>}
    </div>
  )
}
