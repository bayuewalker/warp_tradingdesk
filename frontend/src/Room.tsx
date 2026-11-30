import type { ReactNode } from "react";

type DeskRole = {
  id: string;
  label: string;
  reported: boolean;
  color: string;
};

export function AgentRoom({ roles, chart }: { roles: DeskRole[]; chart: ReactNode }) {
  return (
    <section className="room" aria-label="Agent room">
      <div className="wall">
        <div className="monitor">{chart}</div>
      </div>
      <div className="floor">
        <span className="plant" aria-hidden="true" />
        {roles.map((role) => (
          <div className="station" key={role.id}>
            <Sprite color={role.color} reported={role.reported} />
            <div className="station-desk"><span className="station-screen" /></div>
            <span className="station-name">{role.label}</span>
          </div>
        ))}
        <span className="plant right" aria-hidden="true" />
      </div>
    </section>
  );
}

function Sprite({ color, reported }: { color: string; reported: boolean }) {
  return (
    <svg className="sprite" viewBox="0 0 16 18" aria-hidden="true">
      <rect x="5" y="1" width="6" height="5" fill={color} />
      <rect x="4" y="7" width="8" height="5" fill={reported ? color : "#3a4452"} />
      <rect x="4" y="13" width="3" height="4" fill={color} />
      <rect x="9" y="13" width="3" height="4" fill={color} />
    </svg>
  );
}
