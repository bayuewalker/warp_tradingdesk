import type { CSSProperties, ReactNode } from "react";
import { CandleChart, EquityChart, type ChartLevel } from "./charts";
import { formatPercent, formatPrice, formatR, formatStamp } from "./format";
import { TradingFloor } from "./Floor";
import {
  activeCount,
  AGENT_ORDER,
  buildStations,
  candidateNote,
  cardKind,
  cashTile,
  closedStat,
  countTile,
  decisionText,
  endedSignals,
  floorCaption,
  ledKind,
  markTile,
  meanBand,
  openSignals,
  pendingSignals,
  providerRows,
  matchesFilter,
  queueTile,
  realisedTile,
  recordLabel,
  roleText,
  routeTile,
  ruleLines,
  sampleNote,
  screenerTile,
  SIGNAL_FILTERS,
  signalSymbols,
  statusTone,
  targetText,
  telegramPreview,
  timeline,
  tickerItems,
  type Feed,
  type StationView,
  type ViewId,
} from "./model";
import type { Candle, Desk, Signal } from "./types";
import { Badge, Card, DataTable, FeedGap, Field, Kpi, Stepper, Timeline } from "./ui";

export function DeskScreen({
  view,
  feed,
  desk,
  signal,
  candles,
  candleState,
  run,
  stationId,
  statusFilter,
  onView,
  onSelectSignal,
  onSelectRun,
  onSelectStation,
  onFilter,
}: {
  view: ViewId;
  feed: Feed;
  desk: Desk | null;
  signal: Signal | undefined;
  candles: Candle[];
  candleState: "idle" | "loading" | "ready" | "missing";
  run: Desk["agents"][number] | undefined;
  stationId: string;
  statusFilter: string;
  onView: (view: ViewId) => void;
  onSelectSignal: (id: string) => void;
  onSelectRun: (id: string) => void;
  onSelectStation: (id: string) => void;
  onFilter: (filter: string) => void;
}) {
  const stations = buildStations(feed, desk, run, signal);
  if (view === "overview") return <Overview feed={feed} desk={desk} signal={signal} onView={onView} onSelectSignal={onSelectSignal} />;
  if (view === "screener") return <Screener feed={feed} desk={desk} />;
  if (view === "agents") return <Agents feed={feed} desk={desk} signal={signal} run={run} stations={stations} onSelectRun={onSelectRun} />;
  if (view === "desk") return <TradingDesk feed={feed} desk={desk} signal={signal} candles={candles} candleState={candleState} stations={stations} stationId={stationId} onView={onView} onSelectSignal={onSelectSignal} onSelectStation={onSelectStation} />;
  if (view === "signals") return <Signals feed={feed} desk={desk} signal={signal} statusFilter={statusFilter} onFilter={onFilter} onSelectSignal={onSelectSignal} />;
  if (view === "paper") return <Paper feed={feed} desk={desk} signal={signal} onSelectSignal={onSelectSignal} />;
  if (view === "analytics") return <Analytics feed={feed} desk={desk} />;
  if (view === "risk") return <Risk feed={feed} desk={desk} />;
  if (view === "monitor") return <Monitor feed={feed} run={run} />;
  return <Settings feed={feed} desk={desk} />;
}

export function Ticker({ desk, signalId, onSelectSignal, quietEmpty = false }: { desk: Desk | null; signalId: string; onSelectSignal: (id: string) => void; quietEmpty?: boolean }) {
  if (!desk) return null;
  const items = tickerItems(desk);
  if (items.length === 0) return quietEmpty ? null : <p className="empty">No screened symbols yet.</p>;
  return (
    <div className="ticker">
      <div className="ticker-row">
        {items.map((item) => (
          <button key={item.key} type="button" className={item.signalId && item.signalId === signalId ? "ticker-item on" : "ticker-item"} onClick={() => item.signalId && onSelectSignal(item.signalId)}>
            <b>{item.symbol}</b> {item.text}
          </button>
        ))}
      </div>
    </div>
  );
}

function Overview({
  feed,
  desk,
  signal,
  onView,
  onSelectSignal,
}: {
  feed: Feed;
  desk: Desk | null;
  signal: Signal | undefined;
  onView: (view: ViewId) => void;
  onSelectSignal: (id: string) => void;
}) {
  const count = desk?.performance.count ?? 0;
  const minClosed = desk?.performance.edge.thresholds.min_closed;
  return (
    <>
      <div className="grid k-grid">
        <Kpi label="Paper equity" tile={cashTile()} />
        <Kpi label="Realised R" tile={realisedTile(feed, count, desk?.performance.realised_r ?? null)} />
        <Kpi label="Open positions" tile={countTile(feed, openSignals(desk?.signals ?? []).length, "Open and TP1")} />
        <Kpi label="Active signals" tile={countTile(feed, activeCount(desk?.signals ?? []), "Published, held, pending, open")} />
        <Kpi label="Screener" tile={screenerTile(feed, desk)} />
        <Kpi label="Queue depth" tile={queueTile()} />
        <Kpi label="Provider route" tile={routeTile(feed, desk?.agents[0])} />
        <Kpi label="Closed sample" tile={countTile(feed, count, feed === "live" && desk ? sampleNote(count, minClosed, desk.performance.edge.pass) : "")} />
      </div>
      <Card title="Signal lifecycle" extra={signal ? signal.short_id : "No signal selected"}>
        <FeedGap feed={feed} live={signal ? (
          <>
            <div className="row spread">
              <span className="mono"><b>{signal.symbol}</b> {signal.direction} · {signal.timeframe}</span>
              <span className="row">
                <Badge tone={statusTone(signal.status)}>{signal.status}</Badge>
                <button type="button" className="btn sm" onClick={() => { onSelectSignal(signal.short_id); onView("signals"); }}>Inspect signal</button>
              </span>
            </div>
            <Stepper status={signal.status} />
          </>
        ) : <p className="empty">No signal on the desk API.</p>} />
      </Card>
      <div className="grid two-grid">
        <Card title="Paper equity in R" extra="Closed outcomes">
          <EquityBlock feed={feed} desk={desk} />
        </Card>
        <Card title="Event trail" extra="Signals, runs, and closes">
          <FeedGap feed={feed} live={<Timeline rows={desk ? timeline(desk) : []} empty="No events on the desk API." />} />
        </Card>
      </div>
    </>
  );
}

function Screener({ feed, desk }: { feed: Feed; desk: Desk | null }) {
  const cycle = desk?.screener.cycle_id;
  return (
    <Card title="Screener cycle" extra={cycle ? cycle : "Quotes are not on this feed"}>
      <FeedGap feed={feed} live={
        <DataTable
          headers={["Symbol", "Market", "Bias", "Score", "Selected", "Notes"]}
          empty="No screened symbols yet."
          rows={(desk?.screener.candidates ?? []).map((row) => ({
            key: row.symbol,
            cells: [
              <b key="s">{row.symbol}</b>,
              <Badge key="m">{row.market}</Badge>,
              <span key="d" className={row.direction === "LONG" ? "up" : row.direction === "SHORT" ? "dn" : "mu"}>{row.direction || "—"}</span>,
              <b key="n">{Number.isFinite(row.score) ? row.score.toFixed(1) : "—"}</b>,
              row.selected ? <Badge key="y" tone="ok">yes</Badge> : <span key="n2" className="mu">no</span>,
              <span key="c" className="stack">{candidateNote(row)}</span>,
            ],
          }))}
        />
      } />
      <p className="chart-note">Bid, ask, spread, and ATR are not on the desk API. Stored candles stay with each signal.</p>
    </Card>
  );
}

function Agents({
  feed,
  desk,
  signal,
  run,
  stations,
  onSelectRun,
}: {
  feed: Feed;
  desk: Desk | null;
  signal: Signal | undefined;
  run: Desk["agents"][number] | undefined;
  stations: StationView[];
  onSelectRun: (id: string) => void;
}) {
  const cards = AGENT_ORDER.map((id) => stations.find((station) => station.id === id)).filter((station): station is StationView => Boolean(station));
  return (
    <>
      <Card title="Agent graph" extra="NVIDIA primary, OpenRouter fallback">
        <div className="dag-bar">
          <span className="dag-stage"><b>COMMANDER</b></span>
          <span>→</span>
          <span className="dag-stage">VANTAGE · ATLAS · ORACLE</span>
          <span>→</span>
          <span className="dag-stage">QUANT · SENTINEL</span>
          <span>→</span>
          <span className="dag-stage">AEGIS · risk engine</span>
        </div>
        <FeedGap feed={feed} live={desk && desk.agents.length > 0 ? (
          <div className="row">
            {desk.agents.slice(0, 8).map((item) => (
              <button key={item.id} type="button" className={run?.id === item.id ? "btn sm on" : "btn sm"} onClick={() => onSelectRun(item.id)}>
                {formatStamp(item.started_at)} · {item.status}
              </button>
            ))}
          </div>
        ) : <p className="empty">No agent run on the desk API.</p>} />
      </Card>
      <div className="grid ag-grid">
        {cards.map((station) => (
          <article key={station.id} className={`agent-card ${cardKind(station.status)}`.trim()}>
            <div className="row spread">
              <b>{station.name}</b>
              <Badge tone={statusTone(station.status) || (ledKind(station.status) === "ok" ? "ok" : ledKind(station.status) === "bad" ? "locked" : ledKind(station.status) === "wait" ? "warn" : "")}>{station.status}</Badge>
            </div>
            <p>{station.text}</p>
            <div className="mono mu">{station.meta}</div>
            {signal && roleText(signal, station.id) && roleText(signal, station.id) !== station.text ? <p className="mu">{roleText(signal, station.id)}</p> : null}
          </article>
        ))}
      </div>
      <Card title="Run trace" extra={run ? `${run.mode} · ${run.model_path}` : "No run selected"}>
        <FeedGap feed={feed} live={
          <DataTable
            headers={["Agent", "Status", "Provider", "Model", "Latency", "Tokens", "Summary"]}
            empty="No steps stored on this run."
            rows={(run?.steps ?? []).map((step, index) => ({
              key: `${step.agent}-${index}`,
              cells: [
                <b key="a">{step.agent}</b>,
                <Badge key="s" tone={statusTone(step.status)}>{step.status}</Badge>,
                step.provider?.trim() || "—",
                step.model || "—",
                step.provider?.trim() && typeof step.latency_ms === "number" ? `${step.latency_ms} ms` : "—",
                step.provider?.trim() ? String((step.tokens_in ?? 0) + (step.tokens_out ?? 0)) : "—",
                <span key="t" className="stack">{step.summary || step.error || "—"}</span>,
              ],
            }))}
          />
        } />
      </Card>
    </>
  );
}

function TradingDesk({
  feed,
  desk,
  signal,
  candles,
  candleState,
  stations,
  stationId,
  onView,
  onSelectSignal,
  onSelectStation,
}: {
  feed: Feed;
  desk: Desk | null;
  signal: Signal | undefined;
  candles: Candle[];
  candleState: "idle" | "loading" | "ready" | "missing";
  stations: StationView[];
  stationId: string;
  onView: (view: ViewId) => void;
  onSelectSignal: (id: string) => void;
  onSelectStation: (id: string) => void;
}) {
  const open = openSignals(desk?.signals ?? []).length;
  return (
    <>
      <Card title="Trading floor" extra={floorCaption(feed, open)}>
        <div className="row">
          <button type="button" className="btn sm" onClick={() => onView("risk")}>Risk policy</button>
          <button type="button" className="btn sm" onClick={() => onView("settings")}>Universe</button>
          <Badge tone="paper">READ ONLY · NO BROKER</Badge>
        </div>
        <Ticker desk={desk} signalId={signal?.short_id ?? ""} onSelectSignal={onSelectSignal} />
        <TradingFloor
          stations={stations}
          candles={candleState === "ready" ? candles : []}
          symbolLabel={signal ? `${signal.symbol} ${signal.timeframe}` : ""}
          caption={floorCaption(feed, open)}
          selectedId={stationId}
          onSelect={onSelectStation}
        />
      </Card>
      <div className="grid station-grid">
        {stations.map((station) => (
          <button key={station.id} type="button" className={`station-card ${cardKind(station.status)} ${station.id === stationId ? "on" : ""}`.trim()} style={{ "--c": station.color } as CSSProperties} onClick={() => onSelectStation(station.id)}>
            <div className="row spread">
              <b>{station.name}</b>
              <Badge>{station.tag}</Badge>
            </div>
            <small className="mu">{station.role}</small>
            <div className="mono mu"><i className={`led ${ledKind(station.status)}`} />{station.status}</div>
            <p>{station.text}</p>
          </button>
        ))}
      </div>
      <div className="grid two-grid">
        <Card title="Paper equity in R" extra="No cash balance">
          <EquityBlock feed={feed} desk={desk} short />
        </Card>
        <Card title="Selected signal" extra="Confidence is not a win probability">
          <Proposal feed={feed} signal={signal} />
        </Card>
      </div>
      <Card title={signal ? `${signal.symbol} · ${signal.timeframe}` : "Price action"} extra="Stored candles · entry, stop, target">
        <SymbolBar desk={desk} signal={signal} onSelectSignal={onSelectSignal} />
        <CandleBlock feed={feed} signal={signal} candles={candles} candleState={candleState} />
        <p className="chart-note">Candles stored for this signal. This desk does not open a second price feed.</p>
      </Card>
      <div className="grid two-grid">
        <Card title="Edge thresholds" extra="From the desk API">
          <Rules desk={desk} feed={feed} />
        </Card>
        <Card title="Event trail" extra="Signals, runs, and closes">
          <FeedGap feed={feed} live={<Timeline rows={desk ? timeline(desk) : []} empty="No events on the desk API." />} />
        </Card>
      </div>
      <Card title="Paper book" extra="No order ticket">
        <Books feed={feed} desk={desk} signal={signal} onSelectSignal={onSelectSignal} />
      </Card>
    </>
  );
}

function Signals({
  feed,
  desk,
  signal,
  statusFilter,
  onFilter,
  onSelectSignal,
}: {
  feed: Feed;
  desk: Desk | null;
  signal: Signal | undefined;
  statusFilter: string;
  onFilter: (filter: string) => void;
  onSelectSignal: (id: string) => void;
}) {
  const rows = (desk?.signals ?? []).filter((row) => matchesFilter(row.status, statusFilter));
  const rejected = desk?.performance.lifecycle.REJECTED;
  return (
    <>
      <div className="row">
        {SIGNAL_FILTERS.map((filter) => (
          <button key={filter} type="button" className={filter === statusFilter ? "btn sm on" : "btn sm"} onClick={() => onFilter(filter)}>{filter === "PENDING_ENTRY" ? "PENDING" : filter === "TP1_HIT" ? "TP1" : filter}</button>
        ))}
      </div>
      <Card title="Signal registry" extra={desk ? `${rows.length} shown` : ""}>
        <FeedGap feed={feed} live={<SignalTable rows={rows} selected={signal?.short_id ?? ""} onSelect={onSelectSignal} empty="No signals in this view." />} />
        {typeof rejected === "number" && rejected > 0 ? <p className="chart-note">Rejected signals are counted in lifecycle and omitted from this list ({rejected}).</p> : null}
      </Card>
      {feed === "live" && signal ? (
        <Card title={`Signal ${signal.short_id}`} extra={`${signal.symbol} ${signal.direction}`}>
          <Stepper status={signal.status} />
          <div className="grid two-grid inspector">
            <div>
              <div className="mono label">Levels</div>
              <Levels signal={signal} />
              <p>{decisionText(signal) || "No written rationale on this signal."}</p>
              <p className="chart-note">Confidence {signal.confidence} is a model score, not a win probability. Backend R:R is {formatR(signal.risk_reward)}.</p>
              <div className="row">
                {(signal.reason_codes ?? []).length === 0 ? <span className="mu">No reason codes on this signal.</span> : (signal.reason_codes ?? []).map((code) => <Badge key={code} tone="locked">{code}</Badge>)}
              </div>
            </div>
            <div>
              <div className="mono label">Preview from the signal row</div>
              <div className="tg-bubble">{telegramPreview(signal)}</div>
              <p className="chart-note">Delivery status is not on the desk API.</p>
            </div>
          </div>
        </Card>
      ) : null}
    </>
  );
}

function Paper({ feed, desk, signal, onSelectSignal }: { feed: Feed; desk: Desk | null; signal: Signal | undefined; onSelectSignal: (id: string) => void }) {
  const count = desk?.performance.count ?? 0;
  return (
    <>
      <div className="grid k-grid">
        <Kpi label="Cash balance" tile={cashTile()} />
        <Kpi label="Realised R" tile={realisedTile(feed, count, desk?.performance.realised_r ?? null)} />
        <Kpi label="Unrealised R" tile={markTile(feed, desk?.performance.unrealised_r ?? null, "Open mark, when a candle close is stored", "No open mark")} />
        <Kpi label="Max drawdown" tile={closedStat(feed, count, desk?.performance.max_drawdown ?? 0, "drawdown")} />
      </div>
      <Card title="Paper book" extra="R only · no order ticket">
        <Books feed={feed} desk={desk} signal={signal} onSelectSignal={onSelectSignal} />
      </Card>
    </>
  );
}

function Analytics({ feed, desk }: { feed: Feed; desk: Desk | null }) {
  const count = desk?.performance.count ?? 0;
  const minClosed = desk?.performance.edge.thresholds.min_closed;
  return (
    <>
      <section className="card notice">
        <FeedGap feed={feed} live={desk ? (
          <div className="row spread">
            <div>
              <b>Closed sample n = {count}</b>
              <p className="mu">{typeof minClosed === "number" ? `The edge gate needs ${minClosed} closed paper outcomes. ` : ""}Model confidence is not a win probability.</p>
            </div>
            <Badge tone="warn">{sampleNote(count, minClosed, desk.performance.edge.pass)}</Badge>
          </div>
        ) : null} />
      </section>
      <div className="grid k-grid">
        <Kpi label="Win / loss" tile={{ ...closedStat(feed, count, desk?.performance.win_rate ?? 0, "percent"), value: feed === "live" && desk ? recordLabel(count, desk.performance.trades) : closedStat(feed, count, 0, "percent").value, sub: feed === "live" && count > 0 && desk ? formatPercent(desk.performance.win_rate) : closedStat(feed, count, 0, "percent").sub }} />
        <Kpi label="Expectancy" tile={closedStat(feed, count, desk?.performance.expectancy ?? 0, "r")} />
        <Kpi label="Profit factor" tile={closedStat(feed, count, desk?.performance.profit_factor ?? 0, "plain")} />
        <Kpi label="Max drawdown" tile={closedStat(feed, count, desk?.performance.max_drawdown ?? 0, "drawdown")} />
      </div>
      <div className="grid two-grid">
        <Card title="Equity in R" extra={feed === "live" && desk ? `Mean band ${meanBand(count, desk.performance.edge.mean_ci)}` : ""}>
          <EquityBlock feed={feed} desk={desk} />
        </Card>
        <Card title="By instrument" extra="Closed outcomes">
          <FeedGap feed={feed} live={
            <DataTable
              headers={["Symbol", "Trades", "Win rate", "Average R"]}
              empty="No closed paper outcomes."
              rows={(desk?.performance.by_symbol ?? []).map((row) => ({
                key: row.name,
                cells: [<b key="n">{row.name}</b>, String(row.count), formatPercent(row.win_rate), formatR(row.average_r)],
              }))}
            />
          } />
        </Card>
      </div>
      <Card title="By timeframe" extra="Closed outcomes">
        <FeedGap feed={feed} live={
          <DataTable
            headers={["Timeframe", "Trades", "Win rate", "Average R"]}
            empty="No closed paper outcomes."
            rows={(desk?.performance.by_timeframe ?? []).map((row) => ({
              key: row.name,
              cells: [<b key="n">{row.name}</b>, String(row.count), formatPercent(row.win_rate), formatR(row.average_r)],
            }))}
          />
        } />
      </Card>
    </>
  );
}

function Risk({ feed, desk }: { feed: Feed; desk: Desk | null }) {
  const open = openSignals(desk?.signals ?? []).length;
  const reasons = desk?.performance.edge.reasons ?? [];
  return (
    <div className="grid two-grid">
      <Card title="Edge gate" extra="Read only">
        <FeedGap feed={feed} live={<Rules desk={desk} feed={feed} />} />
        <p className="chart-note">Per-trade risk, daily loss, and spread caps are not on the desk API. This page cannot change them.</p>
      </Card>
      <div>
        <Card title="Exposure" extra="From the signal list">
          <FeedGap feed={feed} live={
            <>
              <Field label="Open positions"><b className="mono">{open}</b></Field>
              <Field label="Active signals"><b className="mono">{activeCount(desk?.signals ?? [])}</b></Field>
              <Field label="Paused"><b className="mono">{desk?.paused ? "yes" : "no"}</b></Field>
              {reasons.length === 0 ? <p className="empty">No edge reasons on this feed.</p> : (
                <div className="row">{reasons.map((reason) => <Badge key={reason} tone="warn">{reason}</Badge>)}</div>
              )}
            </>
          } />
        </Card>
        <Card title="Lifecycle counts" extra="Includes rejected">
          <FeedGap feed={feed} live={lifecycle(desk)} />
        </Card>
        <Boundary />
      </div>
    </div>
  );
}

function Monitor({ feed, run }: { feed: Feed; run: Desk["agents"][number] | undefined }) {
  const rows = providerRows(run?.steps);
  return (
    <>
      <Card title="Process heartbeats" extra="Not on the desk API">
        <p className="empty">Worker, scheduler, and bot heartbeats are not on this feed.</p>
      </Card>
      <div className="grid two-grid">
        <Card title="Latest run providers" extra={run ? run.model_path : "No run"}>
          <FeedGap feed={feed} live={
            <DataTable
              headers={["Provider", "Calls", "Failed steps", "Avg latency", "Tokens"]}
              empty="No model calls stored on the latest selected run."
              rows={rows.map((row) => ({
                key: row.provider,
                cells: [<b key="p">{row.provider}</b>, String(row.calls), String(row.failures), row.latency === null ? "—" : `${row.latency} ms`, String(row.tokens)],
              }))}
            />
          } />
        </Card>
        <Boundary />
      </div>
    </>
  );
}

function Settings({ feed, desk }: { feed: Feed; desk: Desk | null }) {
  const symbols = new Map<string, string>();
  for (const row of desk?.screener.candidates ?? []) symbols.set(row.symbol, row.market);
  return (
    <>
      <Card title="Latest screener universe" extra="Read only">
        <FeedGap feed={feed} live={symbols.size === 0 ? <p className="empty">No screener cycle on this feed.</p> : (
          [...symbols.entries()].map(([symbol, market]) => (
            <Field key={symbol} label={symbol}><Badge>{market}</Badge></Field>
          ))
        )} />
      </Card>
      <Card title="Not on the desk API" extra="Nothing here is editable">
        <Field label="Model ids"><Badge>not on the desk API</Badge></Field>
        <Field label="Scan interval"><Badge>not on the desk API</Badge></Field>
        <Field label="Telegram allowlist"><Badge>not on the desk API</Badge></Field>
        <Field label="Order ticket"><Badge tone="locked">not on this desk</Badge></Field>
      </Card>
      <Boundary />
    </>
  );
}

function Boundary() {
  return (
    <Card title="Build boundary" extra="Not a live probe">
      <Field label="Paper outcomes"><Badge tone="ok">tracked in R</Badge></Field>
      <Field label="Live execution"><Badge tone="locked">disabled</Badge></Field>
      <Field label="Order ticket"><Badge tone="locked">not on this desk</Badge></Field>
      <Field label="MT5 and 3Commas"><Badge tone="locked">not connected</Badge></Field>
      <Field label="Market data"><Badge tone="info">TradingView candles</Badge></Field>
    </Card>
  );
}

function Rules({ feed, desk }: { feed: Feed; desk: Desk | null }) {
  return (
    <FeedGap feed={feed} live={desk && ruleLines(desk).length > 0 ? (
      <pre className="rules">{ruleLines(desk).map((line) => `${line.key}: ${line.value}`).join("\n")}</pre>
    ) : <p className="empty">No rule thresholds on this desk.</p>} />
  );
}

function EquityBlock({ feed, desk, short = false }: { feed: Feed; desk: Desk | null; short?: boolean }) {
  const points = desk?.performance.equity_curve ?? [];
  let body: ReactNode;
  if (feed !== "live") body = <div className="chart-empty">{feed === "loading" ? "Loading." : "No feed connected."}</div>;
  else if (points.length === 0) body = <div className="chart-empty">No closed paper outcomes yet.</div>;
  else body = <EquityChart points={points} />;
  return (
    <>
      <div className={short ? "chart-frame short" : "chart-frame"}>{body}</div>
      <p className="chart-note">R from closed paper outcomes. No cash balance on this feed.</p>
    </>
  );
}

function CandleBlock({
  feed,
  signal,
  candles,
  candleState,
}: {
  feed: Feed;
  signal: Signal | undefined;
  candles: Candle[];
  candleState: "idle" | "loading" | "ready" | "missing";
}) {
  if (feed !== "live") return <div className="chart-frame"><div className="chart-empty">{feed === "loading" ? "Loading." : "No feed connected."}</div></div>;
  if (!signal) return <div className="chart-frame"><div className="chart-empty">No signal selected.</div></div>;
  if (candleState === "loading" || candleState === "idle") return <div className="chart-frame"><div className="chart-empty">Loading stored candles.</div></div>;
  if (candles.length < 2) return <div className="chart-frame"><div className="chart-empty">No candles stored for this signal.</div></div>;
  const target = signal.take_profit[0];
  const levels: ChartLevel[] = [
    { name: "ENTRY", value: signal.entry.price, color: "#22d3ee" },
    { name: "SL", value: signal.stop_loss, color: "#f43f5e" },
    ...(target ? [{ name: "TP", value: target.price, color: "#10b981" }] : []),
  ];
  return <div className="chart-frame"><CandleChart candles={candles} levels={levels} /></div>;
}

function SymbolBar({ desk, signal, onSelectSignal }: { desk: Desk | null; signal: Signal | undefined; onSelectSignal: (id: string) => void }) {
  const symbols = signalSymbols(desk?.signals ?? []);
  if (symbols.length === 0) return null;
  return (
    <div className="row">
      {symbols.map((symbol) => (
        <button key={symbol} type="button" className={signal?.symbol === symbol ? "btn sm on" : "btn sm"} onClick={() => {
          const next = desk?.signals.find((row) => row.symbol === symbol);
          if (next) onSelectSignal(next.short_id);
        }}>{symbol}</button>
      ))}
    </div>
  );
}

function Proposal({ feed, signal }: { feed: Feed; signal: Signal | undefined }) {
  return (
    <FeedGap feed={feed} live={!signal ? <p className="empty">No setup on the desk API.</p> : (
      <>
        <div className="grid k-grid">
          <Kpi label="Direction" tile={{ value: signal.direction, sub: signal.entry.type, tone: signal.direction === "LONG" ? "up" : "dn" }} />
          <Kpi label="Prefilter" tile={{ value: Number.isFinite(signal.prefilter.score) ? signal.prefilter.score.toFixed(1) : "—", sub: "Candidate score", tone: "" }} />
          <Kpi label="Instrument" tile={{ value: signal.symbol, sub: `${signal.timeframe} · ${signal.status}`, tone: "" }} />
        </div>
        <Levels signal={signal} />
        <p>{decisionText(signal) || "No written rationale on this signal."}</p>
        <p className="chart-note">Confidence {signal.confidence} is a model score, not a win probability.</p>
      </>
    )} />
  );
}

function Levels({ signal }: { signal: Signal }) {
  const target = signal.take_profit[0];
  return (
    <div className="levels">
      <div><small>ENTRY</small><b>{formatPrice(signal.entry.price)}</b></div>
      <div><small>STOP</small><b className="dn">{formatPrice(signal.stop_loss)}</b></div>
      <div><small>TARGET</small><b className="up">{target ? formatPrice(target.price) : "—"}</b></div>
    </div>
  );
}

function Books({
  feed,
  desk,
  signal,
  onSelectSignal,
}: {
  feed: Feed;
  desk: Desk | null;
  signal: Signal | undefined;
  onSelectSignal: (id: string) => void;
}) {
  return (
    <FeedGap feed={feed} live={desk ? (
      <>
        <div className="mono mu">Open ({openSignals(desk.signals).length})</div>
        <SignalTable rows={openSignals(desk.signals)} selected={signal?.short_id ?? ""} onSelect={onSelectSignal} empty="No open positions." />
        <div className="mono mu gap">Pending ({pendingSignals(desk.signals).length})</div>
        <SignalTable rows={pendingSignals(desk.signals)} selected={signal?.short_id ?? ""} onSelect={onSelectSignal} empty="No pending signals." />
        <div className="mono mu gap">Ended ({endedSignals(desk.signals).length})</div>
        <SignalTable rows={endedSignals(desk.signals)} selected={signal?.short_id ?? ""} onSelect={onSelectSignal} empty="No expired or invalidated signals." />
        <div className="mono mu gap">Closed ledger ({desk.performance.trades.length})</div>
        <DataTable
          headers={["Time", "Symbol", "TF", "R", "Reason"]}
          empty="No closed paper outcomes."
          rows={desk.performance.trades.map((trade, index) => ({
            key: `${trade.at}-${trade.symbol}-${index}`,
            cells: [
              formatStamp(trade.at),
              <b key="s">{trade.symbol}</b>,
              trade.timeframe,
              <span key="r" className={trade.realised_r > 0 ? "up" : trade.realised_r < 0 ? "dn" : ""}>{formatR(trade.realised_r)}</span>,
              trade.close_reason || "—",
            ],
          }))}
        />
        <p className="chart-note">Per-position mark, size, and fees are not on the desk API. Unrealised R, when present, is the stored aggregate.</p>
      </>
    ) : null} />
  );
}

function SignalTable({ rows, selected, onSelect, empty }: { rows: Signal[]; selected: string; onSelect: (id: string) => void; empty: string }) {
  return (
    <DataTable
      headers={["Symbol", "Side", "TF", "State", "Entry", "Stop", "Target", "R:R", "Inspect"]}
      empty={empty}
      rows={rows.map((row) => ({
        key: row.short_id,
        selected: row.short_id === selected,
        onSelect: () => onSelect(row.short_id),
        cells: [
          <b key="s">{row.symbol}</b>,
          <span key="d" className={row.direction === "LONG" ? "up" : "dn"}>{row.direction}</span>,
          row.timeframe,
          <Badge key="st" tone={statusTone(row.status)}>{row.status}</Badge>,
          `${row.entry.type} ${formatPrice(row.entry.price)}`,
          formatPrice(row.stop_loss),
          targetText(row),
          formatR(row.risk_reward),
          <button key="b" type="button" className="btn sm" onClick={() => onSelect(row.short_id)}>Inspect</button>,
        ],
      }))}
    />
  );
}

function lifecycle(desk: Desk | null) {
  const counts = desk?.performance.lifecycle ?? {};
  const entries = Object.entries(counts);
  if (entries.length === 0) return <p className="empty">No signals stored.</p>;
  return (
    <div className="row">
      {entries.map(([status, count]) => <Badge key={status} tone={statusTone(status)}>{status} {count}</Badge>)}
    </div>
  );
}
