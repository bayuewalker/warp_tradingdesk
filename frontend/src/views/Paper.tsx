import { Card, Kpi, Tbl } from "../components";
import { PHASE2 } from "../lib/stations";

// Paper trading is deferred to phase 2 (ADR-005). The view keeps the prototype layout with honest empty states.
export function Paper() {
  return (
    <div className="phase2" title={PHASE2}>
      <div className="grid k-grid" style={{ marginBottom: 12 }}>
        <Kpi l="Virtual Cash Balance" v="—" s="Phase 2 · no paper account" />
        <Kpi l="Paper Account Equity" v="—" s="Phase 2 · no paper account" />
        <Kpi l="Unrealized P&L" v="—" s="No simulated positions" />
        <Kpi l="Max Ledger Drawdown" v="—" s="No paper ledger" />
      </div>
      <Card t="Open Paper Positions" r={PHASE2}>
        <Tbl h={["Position ID", "Symbol", "Dir", "Size", "Fill Price", "Mark", "Stop Loss", "Take Profit", "Fee", "Unrealized P&L", "Control"]} empty="Paper engine disabled · signals only (ADR-005)">
          {[]}
        </Tbl>
      </Card>
      <Card t="Pending Working Limit Orders">
        <Tbl h={["Order ID", "Symbol", "Dir", "Type", "Limit Price", "Size", "Age"]} empty="No orders exist: execution is disabled">
          {[]}
        </Tbl>
      </Card>
      <Card t="Immutable Paper Ledger" r="Conservative collision rule: stop evaluated before target">
        <Tbl h={["Timestamp", "Symbol", "Dir", "Exit Price", "R-Multiple", "Net P&L", "Fee", "Close Reason", "Source"]} empty="Ledger arrives with the phase-2 paper engine (PR-020/021)">
          {[]}
        </Tbl>
      </Card>
    </div>
  );
}
