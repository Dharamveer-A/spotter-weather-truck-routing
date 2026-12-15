import type { RouteCheckpoint } from '../types';

interface Props {
  routeName: string;
  checkpoints: RouteCheckpoint[];
}

export function CheckpointTable({ routeName, checkpoints }: Props) {
  return (
    <div
      tabIndex={0}
      role="region"
      aria-labelledby="checkpoint-table-caption"
      className="table-wrapper"
    >
      <table className="checkpoint-table">
        <caption id="checkpoint-table-caption">
          Weather Checkpoints — {routeName} ({checkpoints.length} samples)
        </caption>
        <thead>
          <tr>
            <th>Mile</th>
            <th>ETA</th>
            <th>Risk</th>
            <th>Wind</th>
            <th>Rain</th>
            <th>Snow</th>
            <th>Load Rule</th>
          </tr>
        </thead>
        <tbody>
          {checkpoints.map((cp) => (
            <tr key={cp.index}>
              <th>{cp.milepost} mi</th>
              <td>
                {new Date(cp.eta_iso).toLocaleString(undefined, {
                  month: 'short',
                  day: 'numeric',
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </td>
              <td>
                <span
                  className="risk-badge"
                  style={{ backgroundColor: cp.risk_color }}
                >
                  {cp.risk_label}
                </span>
              </td>
              <td>{cp.weather.wind_mph} mph</td>
              <td>{cp.weather.rain_in_hr} in/hr</td>
              <td>{cp.weather.snow_in_hr} in/hr</td>
              <td>{cp.load_rule_applied ?? '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
