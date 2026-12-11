/**
 * Original 3D-style SVG icons for SkillBridge ATS (added for SkillBridge).
 * Isometric shapes with gradient shading and a soft ground shadow. Drawn for
 * this project, so no third-party licence applies. Gradient ids are derived
 * from the icon name; two copies of one icon share identical definitions.
 */

import * as React from 'react';

export type Icon3DName =
  | 'resume'
  | 'target'
  | 'chart'
  | 'path'
  | 'team'
  | 'shield'
  | 'database'
  | 'compass';

const PALETTES: Record<Icon3DName, [string, string, string]> = {
  resume: ['#7aa2ff', '#3b5bdb', '#22378f'],
  target: ['#ff8a8a', '#e03131', '#8f1d1d'],
  chart: ['#63e6be', '#12b886', '#0b6b4f'],
  path: ['#ffd43b', '#f59f00', '#a35f00'],
  team: ['#d0a2ff', '#8e44ec', '#5a1fa3'],
  shield: ['#66d9e8', '#1098ad', '#0b5c69'],
  database: ['#ffa8d2', '#e64980', '#99214f'],
  compass: ['#a5d8ff', '#339af0', '#1b5d94'],
};

function Defs({ id, colors }: { id: string; colors: [string, string, string] }) {
  const [light, mid, dark] = colors;
  return (
    <defs>
      <linearGradient id={`${id}-top`} x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stopColor="#ffffff" stopOpacity="0.9" />
        <stop offset="1" stopColor={light} />
      </linearGradient>
      <linearGradient id={`${id}-left`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor={mid} />
        <stop offset="1" stopColor={dark} />
      </linearGradient>
      <linearGradient id={`${id}-right`} x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stopColor={light} />
        <stop offset="1" stopColor={mid} />
      </linearGradient>
      <radialGradient id={`${id}-shadow`} cx="0.5" cy="0.5" r="0.5">
        <stop offset="0" stopColor="#000000" stopOpacity="0.28" />
        <stop offset="1" stopColor="#000000" stopOpacity="0" />
      </radialGradient>
    </defs>
  );
}

function Shape({ name, id }: { name: Icon3DName; id: string }) {
  const top = `url(#${id}-top)`;
  const left = `url(#${id}-left)`;
  const right = `url(#${id}-right)`;
  switch (name) {
    case 'resume':
      return (
        <g>
          <path d="M18 22 L46 10 L74 22 L74 70 L46 82 L18 70 Z" fill={left} />
          <path d="M46 10 L74 22 L74 70 L46 82 Z" fill={right} />
          <path d="M22 26 L46 16 L66 25 L66 66 L46 75 L22 65 Z" fill={top} />
          <path
            d="M28 33 L52 23 M28 41 L58 28 M28 49 L58 36 M28 57 L48 48"
            stroke="#ffffff"
            strokeOpacity="0.85"
            strokeWidth="3.5"
            strokeLinecap="round"
          />
        </g>
      );
    case 'target':
      return (
        <g>
          <ellipse cx="46" cy="52" rx="34" ry="20" fill={left} />
          <ellipse cx="46" cy="46" rx="34" ry="20" fill={right} />
          <ellipse cx="46" cy="46" rx="24" ry="14" fill={top} />
          <ellipse cx="46" cy="46" rx="14" ry="8" fill={right} />
          <ellipse cx="46" cy="46" rx="6" ry="3.5" fill="#ffffff" />
          <path d="M46 46 L70 18" stroke={left} strokeWidth="4" strokeLinecap="round" />
          <path d="M66 16 L76 14 L72 24 Z" fill={right} />
        </g>
      );
    case 'chart':
      return (
        <g>
          {[
            { x: 14, h: 22 },
            { x: 36, h: 38 },
            { x: 58, h: 54 },
          ].map(({ x, h }) => (
            <g key={x}>
              <path
                d={`M${x} ${74 - h} L${x + 10} ${69 - h} L${x + 20} ${74 - h} L${x + 20} 74 L${x + 10} 79 L${x} 74 Z`}
                fill={left}
              />
              <path
                d={`M${x + 10} ${79 - h} L${x + 20} ${74 - h} L${x + 20} 74 L${x + 10} 79 Z`}
                fill={right}
              />
              <path
                d={`M${x} ${74 - h} L${x + 10} ${69 - h} L${x + 20} ${74 - h} L${x + 10} ${79 - h} Z`}
                fill={top}
              />
            </g>
          ))}
        </g>
      );
    case 'path':
      return (
        <g>
          <path
            d="M14 70 C 30 70, 30 46, 46 46 S 62 22, 78 22"
            stroke={left}
            strokeWidth="10"
            fill="none"
            strokeLinecap="round"
          />
          <path
            d="M14 66 C 30 66, 30 42, 46 42 S 62 18, 78 18"
            stroke={top}
            strokeWidth="6"
            fill="none"
            strokeLinecap="round"
          />
          {[
            [14, 66],
            [46, 42],
            [78, 18],
          ].map(([x, y]) => (
            <g key={x}>
              <circle cx={x} cy={y + 3} r="8" fill={left} />
              <circle cx={x} cy={y} r="8" fill={right} />
              <circle cx={x - 2} cy={y - 2} r="3" fill="#ffffff" fillOpacity="0.8" />
            </g>
          ))}
        </g>
      );
    case 'team':
      return (
        <g>
          <ellipse cx="32" cy="70" rx="18" ry="9" fill={left} />
          <path d="M14 70 C 14 52, 50 52, 50 70 Z" fill={right} />
          <circle cx="32" cy="40" r="11" fill={right} />
          <circle cx="29" cy="37" r="4" fill="#ffffff" fillOpacity="0.6" />
          <ellipse cx="60" cy="66" rx="18" ry="9" fill={left} />
          <path d="M42 66 C 42 46, 78 46, 78 66 Z" fill={top} />
          <circle cx="60" cy="33" r="11" fill={top} />
          <circle cx="57" cy="30" r="4" fill="#ffffff" fillOpacity="0.8" />
        </g>
      );
    case 'shield':
      return (
        <g>
          <path
            d="M46 10 L76 22 L74 50 C 72 66, 60 76, 46 84 C 32 76, 20 66, 18 50 L16 22 Z"
            fill={left}
          />
          <path d="M46 10 L76 22 L74 50 C 72 66, 60 76, 46 84 Z" fill={right} />
          <path
            d="M46 18 L68 27 L66 50 C 65 62, 56 70, 46 76 C 36 70, 27 62, 26 50 L24 27 Z"
            fill={top}
          />
          <path
            d="M35 47 L43 55 L58 38"
            stroke="#ffffff"
            strokeWidth="5"
            fill="none"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </g>
      );
    case 'database':
      return (
        <g>
          {[56, 40, 24].map((y, i) => (
            <g key={y}>
              <path
                d={`M18 ${y} L18 ${y + 12} A28 10 0 0 0 74 ${y + 12} L74 ${y} Z`}
                fill={i === 2 ? right : left}
              />
              <ellipse cx="46" cy={y} rx="28" ry="10" fill={top} />
            </g>
          ))}
        </g>
      );
    case 'compass':
      return (
        <g>
          <ellipse cx="46" cy="52" rx="32" ry="30" fill={left} />
          <circle cx="46" cy="46" r="30" fill={right} />
          <circle cx="46" cy="46" r="23" fill={top} />
          <path d="M46 26 L52 46 L46 66 L40 46 Z" fill={left} />
          <path d="M46 26 L52 46 L46 46 Z" fill="#ffffff" fillOpacity="0.7" />
        </g>
      );
  }
}

export function Icon3D({
  name,
  size = 64,
  className,
  label,
}: {
  name: Icon3DName;
  size?: number;
  className?: string;
  /** Accessible name; omit for decorative icons. */
  label?: string;
}) {
  const id = `sb3d-${name}`;
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 92 96"
      className={className}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <Defs id={id} colors={PALETTES[name]} />
      <ellipse cx="46" cy="88" rx="30" ry="6" fill={`url(#${id}-shadow)`} />
      <Shape name={name} id={id} />
    </svg>
  );
}
