export default function Lightbox({ src, caption, onClose }: { src: string | null; caption?: string; onClose: () => void }) {
  if (!src) return null;
  return (
    <div className="lightbox" onClick={onClose}>
      <img src={src} alt={caption || ""} />
      {caption && <div className="lb-cap">{caption} · bấm để đóng</div>}
    </div>
  );
}
