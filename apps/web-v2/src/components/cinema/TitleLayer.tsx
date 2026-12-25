import { useEffect, type CSSProperties } from 'react';
import { ANIMS, charStyle, fontStack, lineStyle, loadFont, TREATMENTS, type TitleCard, type TitlePosition } from '@/cinema/fx/titles';

const POS: Record<TitlePosition, CSSProperties> = {
  center: { inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', textAlign: 'center', padding: '0 8%' },
  'lower-third': { left: '6%', right: '30%', bottom: '14%' },
  'bottom-left': { left: '6%', right: '20%', bottom: '8%' },
  'top-left': { left: '6%', right: '20%', top: '9%' },
  top: { left: '8%', right: '8%', top: '9%', textAlign: 'center' },
};

/** Renders a title card; k is the entrance amount from 0 (hidden) to 1 (settled). */
export default function TitleLayer({ title, k }: { title: TitleCard; k: number }) {
  useEffect(() => {
    loadFont(title.font);
  }, [title.font]);

  const tr = TREATMENTS.find((x) => x.id === title.treatment) ?? TREATMENTS[0];
  const anim = ANIMS.find((a) => a.id === title.anim) ?? ANIMS[0];
  const text = tr.upper ? title.text.toUpperCase() : title.text;
  const look = tr.style(title.font, title.color);
  const clipText = 'backgroundClip' in look;
  const chars = [...text];
  const words = text.split(' ');
  const offsets = words.reduce<number[]>((acc, w, i) => (acc.push(i ? acc[i - 1] + [...words[i - 1]].length + 1 : 0), acc), []);

  return (
    <div className="pointer-events-none absolute" style={{ ...POS[title.position], fontFamily: fontStack(title.font), fontSize: `${title.size}cqw`, lineHeight: 1.08 }} aria-hidden>
      <div style={anim.perChar ? undefined : lineStyle(anim.id, k)}>
        {anim.perChar ? (
          <span style={clipText ? undefined : look}>
            {words.map((word, wi) => (
              <span key={wi} style={{ display: 'inline-block', whiteSpace: 'nowrap' }}>
                {[...word].map((ch, j) => {
                  const i = offsets[wi] + j;
                  return (
                    <span key={j} style={{ display: 'inline-block', ...(clipText ? look : {}), ...charStyle(anim.id, k, i, chars.length) }}>
                      {ch}
                    </span>
                  );
                })}
                {wi < words.length - 1 && '\u00a0'}
              </span>
            ))}
          </span>
        ) : (
          <span style={look}>{text}</span>
        )}
      </div>
      {title.sub && (
        <div style={{ fontFamily: 'Inter, sans-serif', fontSize: '0.26em', fontWeight: 500, letterSpacing: '0.24em', textTransform: 'uppercase', color: title.color, marginTop: '0.7em', opacity: Math.max(0, k * 1.6 - 0.6) * 0.85 }}>{title.sub}</div>
      )}
    </div>
  );
}
