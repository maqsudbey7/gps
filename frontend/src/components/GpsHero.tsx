/** Kirish sahifasi uchun animatsiyali GPS illyustratsiyasi: xarita to'ri, yo'l izi, harakatlanuvchi transport va signal to'lqinlari. Faqat SVG/CSS. */
export default function GpsHero() {
  const route = "M40 430 C120 400 140 300 230 290 S360 330 420 240 S560 170 600 90";
  const route2 = "M60 120 C140 150 200 120 260 170 S380 230 470 210 S580 260 610 330";
  return (
    <svg aria-hidden="true" viewBox="-120 -20 900 560" className="h-full w-full" preserveAspectRatio="xMidYMid meet">
      <defs>
        <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="#ffffff" strokeOpacity="0.07" /></pattern>
        <linearGradient id="trail" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stopColor="#38bdf8" stopOpacity="0" /><stop offset="1" stopColor="#38bdf8" /></linearGradient>
        <radialGradient id="glow"><stop offset="0" stopColor="#38bdf8" stopOpacity="0.55" /><stop offset="1" stopColor="#38bdf8" stopOpacity="0" /></radialGradient>
      </defs>
      <rect x="-120" y="-20" width="900" height="560" fill="url(#grid)" />
      {/* shahar "bloklari" */}
      {[[70, 60, 90, 50], [190, 80, 60, 70], [300, 40, 110, 60], [470, 60, 70, 90], [90, 330, 80, 60], [330, 370, 100, 70], [500, 360, 80, 80]].map(([x, y, w, h], i) => (
        <rect key={i} x={x} y={y} width={w} height={h} rx="6" fill="#ffffff" fillOpacity="0.04" stroke="#ffffff" strokeOpacity="0.06" />))}
      {/* ikkinchi, xira marshrut */}
      <path d={route2} fill="none" stroke="#a78bfa" strokeOpacity="0.5" strokeWidth="3" strokeLinecap="round" strokeDasharray="2 10" className="gps-dash" />
      {/* asosiy marshrut: oq ramka + rangli iz */}
      <path d={route} fill="none" stroke="#ffffff" strokeOpacity="0.15" strokeWidth="12" strokeLinecap="round" />
      <path d={route} fill="none" stroke="url(#trail)" strokeWidth="5" strokeLinecap="round" className="gps-draw" pathLength={1} />
      {/* boshlang'ich va yakuniy nuqtalar */}
      <circle cx="40" cy="430" r="7" fill="#22c55e" stroke="#fff" strokeWidth="2" />
      <g transform="translate(600 90)">
        <circle r="26" fill="url(#glow)" className="gps-pulse" />
        <path d="M0 -26 C12 -26 20 -17 20 -7 C20 8 0 24 0 24 C0 24 -20 8 -20 -7 C-20 -17 -12 -26 0 -26Z" fill="#ef4444" stroke="#fff" strokeWidth="2.5" />
        <circle cy="-8" r="6" fill="#fff" />
      </g>
      {/* harakatlanuvchi transport (marshrut bo'ylab) */}
      <g>
        <animateMotion dur="9s" repeatCount="indefinite" path={route} rotate="auto" />
        <circle r="20" fill="url(#glow)" className="gps-pulse" />
        <circle r="9" fill="#38bdf8" stroke="#fff" strokeWidth="3" />
        <path d="M0 -4 L4 4 L0 2 L-4 4Z" fill="#fff" transform="rotate(90)" />
      </g>
      {/* ma'lumot "chiplari" */}
      <g transform="translate(380 410)" className="gps-float">
        <rect width="200" height="64" rx="14" fill="#0b1b45" fillOpacity="0.85" stroke="#ffffff" strokeOpacity="0.2" />
        <circle cx="26" cy="32" r="6" fill="#22c55e" />
        <text x="42" y="28" fill="#fff" fontSize="13" fontWeight="600">62 km/h · Online</text>
        <text x="42" y="47" fill="#94a3b8" fontSize="11">GPS · 10 sat</text>
      </g>
      <g transform="translate(36 40)" className="gps-float2">
        <rect width="170" height="56" rx="14" fill="#0b1b45" fillOpacity="0.85" stroke="#ffffff" strokeOpacity="0.2" />
        <text x="16" y="24" fill="#94a3b8" fontSize="11">Fuel</text>
        <text x="16" y="44" fill="#fff" fontSize="16" fontWeight="700">111 L · 33 L/100km</text>
      </g>
    </svg>
  );
}
