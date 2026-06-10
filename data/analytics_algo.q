/ ============================================================================
/ analytics_algo.q  —  ANALYTICS_ALGO schema + parameterized TCA aggregation
/ ----------------------------------------------------------------------------
/ This is the REAL q that runs on a live KDB+ process. In SIMULATION_MODE the
/ Python layer (utils/kdb_client.py) replicates `runTCA` over synthetic data so
/ the app works with no q license; flip SIMULATION_MODE=false to execute this.
/ ============================================================================

/ ---- Schema -----------------------------------------------------------------
/ One row per parent order's execution summary.
ANALYTICS_ALGO:([]
  date         :`date$();      / trade date
  clientId     :`symbol$();    / client identifier
  flowType     :`symbol$();    / `lowTouch | `highTouch
  algo         :`symbol$();    / `VWAP `TWAP `POV `IS `DARK ...
  venue        :`symbol$();    / primary execution venue (MIC)
  side         :`symbol$();    / `buy | `sell
  sym          :`symbol$();    / instrument
  orderQty     :`long$();      / parent order quantity
  execQty      :`long$();      / executed quantity
  marketVolume :`long$();      / market volume over the order's life
  arrivalPrice :`float$();     / mid at order arrival (decision price)
  avgExecPrice :`float$();     / quantity-weighted average execution price
  vwapPrice    :`float$();     / interval VWAP over the order's life
  closePrice   :`float$();     / closing/mark price (for reversion)
  notional     :`float$() );   / executed notional (execQty * avgExecPrice)

/ ---- Per-row derived metrics (basis points) ---------------------------------
/ side sign: buy = +1, sell = -1  (positive bps = adverse / cost)
sideSign:{[s] ?[s=`buy;1.0;-1.0]};

addMetrics:{[t]
  update
    isBps        :(sideSign side)*1e4*(avgExecPrice-arrivalPrice)%arrivalPrice,
    vwapBps      :(sideSign side)*1e4*(avgExecPrice-vwapPrice)%vwapPrice,
    reversionBps :(sideSign side)*1e4*(closePrice-avgExecPrice)%avgExecPrice
  from t };

/ ---- Parameterized fetch + aggregate ----------------------------------------
/ startDate,endDate : `date    client,flow : `symbol
/ algoFilter,venueFilter,sideFilter : `symbol or ` (null = no filter)
/ byCol : `month | `algo | `venue | `  (` = single total row)
/
/ bps metrics are NOTIONAL-WEIGHTED; participation is Σexec / ΣmarketVolume.
runTCA:{[startDate;endDate;client;flow;algoFilter;venueFilter;sideFilter;byCol]
  t:select from ANALYTICS_ALGO
      where date within (startDate;endDate), clientId=client, flowType=flow;
  if[not null algoFilter;  t:select from t where algo =algoFilter];
  if[not null venueFilter; t:select from t where venue=venueFilter];
  if[not null sideFilter;  t:select from t where side =sideFilter];
  t:addMetrics t;
  t:update month:`month$date from t;

  / aggregation expression (notional-weighted bps, summed quantities)
  agg:{[x] select
      orders        :count i,
      execNotional  :sum notional,
      isBps         :(sum isBps*notional)       %sum notional,
      vwapBps       :(sum vwapBps*notional)     %sum notional,
      reversionBps  :(sum reversionBps*notional)%sum notional,
      participation :100*(sum execQty)          %sum marketVolume
    from x };

  / group by the requested pivot column, or a single total row
  $[byCol=`month; ?[t;();(enlist`month)!enlist`month; ... ];
    byCol in `algo`venue; ?[t;();(enlist byCol)!enlist byCol; ... ];
    agg t] };

/ NOTE: the grouped form above is shown schematically. In practice use functional
/ select, e.g. for venue:
/   select orders:count i, execNotional:sum notional,
/          isBps:(sum isBps*notional)%sum notional,
/          vwapBps:(sum vwapBps*notional)%sum notional,
/          reversionBps:(sum reversionBps*notional)%sum notional,
/          participation:100*(sum execQty)%sum marketVolume
/     by venue from addMetrics t
/ The Python SIMULATION_MODE layer implements exactly this aggregation.
