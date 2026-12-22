import json
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import plotly.graph_objects as go

AGGREGATION = {
    'discharge_mm': 'sum',
    # 'discharge_mm_sim': 'sum',
    'filling': 'mean',
    'inflow': 'mean',
    'inflow_mm': 'sum',
    'outflow': 'mean',
    'outflow_mm': 'sum',
    'pet_mm': 'sum',
    'precip_mm': 'sum',
    'storage_mcm': 'mean',
    'storage': 'mean',
    'temp_degC': 'mean',
}

ROUNDING = {
    'discharge_mm': 1,
    # 'discharge_mm_sim': 1,
    'filling': 3,
    'inflow': 3,
    'inflow_cms': 3,
    'inflow_mm': 1,
    'outflow': 3,
    'outflow_cms': 3,
    'outflow_mm': 1,
    'pet_mm': 1,
    'precip_mm': 1,
    'temp_degC': 1,
    'storage': 3,
    'storage_mcm': 3,
}


def _define_mapping(timeseries: pd.DataFrame, mapping: Dict) -> Dict:
    """
    Finds the mapping between the columns of a time series with some action to be applied on
    it, such as aggregation, rounding, etc

    Parameters:
    -----------
    timeseries: pandas.DataFrame
        The mapping will be applied to its columns
    mapping: dictionary
        It contains the simplified variable names (e.g. variable_unit) and the value to be mapped

    Returns:
    --------
    dictionary
        A dictionary that maps the action to be applied upon the columns in 'timeseries' whose name 
        starts with one of the values in 'mapping'
    """
    dct = {}
    for key, value in mapping.items():
        cols = timeseries.columns[timeseries.columns.str.startswith(key)]
        if len(cols) > 0:
            dct.update({col: value for col in cols}),
    return dct


def compute_monthly_climatology(timeseries: pd.DataFrame) -> pd.DataFrame:
    """Creates a monthly climatology by resampling the daily data and then averaging across months."""

    agg_logic = _define_mapping(timeseries, AGGREGATION)
    if len(agg_logic) == 0:
        raise ValueError("No variables in the timeseries match the aggregation logic.")
    round_logic = _define_mapping(timeseries, ROUNDING)
    
    # resample to monthly time series
    ts_monthly = timeseries.resample('MS').agg(agg_logic)
    # compute monthly averages
    ts_monthly = ts_monthly.groupby(ts_monthly.index.month).mean()

    return ts_monthly.round(round_logic)


def compute_annual_timeseries(
        timeseries: pd.DataFrame, 
        rule: str = 'YS-OCT'
    ) -> pd.DataFrame:
    """Creates the annual time series by resampling the daily data.
    
    Parameters
    ----------
    timeseries: pd.DataFrame
        Daily time series
    rule: string
        How to aggregate the years. By default, it uses hydrological years (start in October)
    """

    agg_logic = _define_mapping(timeseries, AGGREGATION)
    if len(agg_logic) == 0:
        raise ValueError("No variables in the timeseries match the aggregation logic.")
    round_logic = _define_mapping(timeseries, ROUNDING)
    
    # resample to yearly time series
    ts_year = timeseries.resample(rule).agg(agg_logic)
    ts_year.replace(0, np.nan, inplace=True)

    return ts_year.round(round_logic)


def compute_climatology(
        timeseries: pd.DataFrame, 
        rule: str = 'YS-OCT'
    ) -> pd.DataFrame:
    """Computes climatological values.
    
    Parameters
    ----------
    timeseries: pd.DataFrame
        Daily time series
    rule: string
        How to aggregate the years. By default, it uses hydrological years (start in October)
    """

    timeseries_year = compute_annual_timeseries(timeseries, rule)
    climatology = pd.DataFrame(timeseries_year.mean(skipna=True, axis=0)).transpose()

    round_logic = _define_mapping(climatology, ROUNDING)
    return climatology.round(round_logic).squeeze()


def compute_annual_timeseries(
        timeseries: pd.DataFrame, 
        rule: str = 'YS-OCT'
    ) -> pd.DataFrame:
    """Creates the annual time series by resampling the daily data.
    
    Parameters
    ----------
    timeseries: pd.DataFrame
        Daily time series
    rule: string
        How to aggregate the years. By default, it uses hydrological years (start in October)
    """

    def scaled_sum(series):
        """Custom function to compute the sum with missing values"""
        if series.isna().all():
            return np.nan
        return series.mean() * len(series)

    agg_logic = _define_mapping(timeseries, AGGREGATION)
    agg_logic = {col: scaled_sum if func == 'sum' else func for col, func in agg_logic.items()}
    # agg_logic = {}
    # for var, func in AGGREGATION.items():
    #     if var not in timeseries.columns:
    #         continue
    #     if func == 'sum':
    #         agg_logic[var] = scaled_sum
    #     else:
    #         agg_logic[var] = func
    if len(agg_logic) == 0:
        raise ValueError("No variables in the timeseries match the aggregation logic.")
    round_logic = _define_mapping(timeseries, ROUNDING)
    
    # 1. Resample and aggregate
    resampled = timeseries.resample(rule)
    ts_year = resampled.agg(agg_logic)
    
    # 2. Safety Check: Mask years with too much missing data
    n_data = resampled.count()
    n_days = resampled.size()
    for col in ts_year.columns:
        mask = n_data[col] < (n_days * 0.90)
        ts_year.loc[mask, col] = np.nan

    ts_year.replace(0, np.nan, inplace=True)

    return ts_year.round(round_logic)


def define_y_limits(
        df: pd.DataFrame,
        round_primary: int,
        scale: float = 1,
        cols_primary: Tuple = ('precip_mm', 'discharge_mm', 'pet_mm'),
        cols_secondary: Tuple | None = ('temp_degC')
):
    """
    """
    
    eps = round_primary / 10
    
    # 1. Define mm limits

    # extract values
    cols_primary = df.columns[df.columns.str.startswith(cols_primary)]
    pri_vals = df[cols_primary].values.flatten()
    pri_vals = pri_vals[~np.isnan(pri_vals)]   

    # define min/max values
    pri_min = 0.0
    pri_max = np.nanmax(pri_vals) if pri_vals.size > 0 else 100
    pri_max = np.ceil(pri_max / round_primary) * round_primary

    # 2. Define °C limits
    if cols_secondary is not None:
        round_sec = round_primary / scale

        # extract values
        cols_secondary = df.columns[df.columns.str.startswith(cols_secondary)]
        sec_vals = df[cols_secondary].values.flatten()
        sec_vals = sec_vals[~np.isnan(sec_vals)]

        # define min/max values
        sec_min = np.nanmin(sec_vals) if sec_vals.size > 0 else 0
        sec_min = np.floor(sec_min / round_sec) * round_sec
        sec_max = np.nanmax(sec_vals) if sec_vals.size > 0 else 30
        sec_max = np.ceil(sec_max / round_sec) * round_sec
        
        # Sync the scales
        pri_min = min(pri_min, sec_min * scale) #- eps
        sec_min = pri_min / scale
        pri_max = max(pri_max, sec_max * scale) + eps
        sec_max = pri_max / scale
    else:
        # pri_min -= eps
        pri_max += eps
        sec_min, sec_max = None, None

    return [pri_min, pri_max], [sec_min, sec_max]


def _identity(x: np.ndarray) -> np.ndarray:
    return x


def _sqrt(x: np.ndarray) -> np.ndarray:
    with np.errstate(invalid='ignore'):  # negative values become NaN
        return np.sqrt(x)


def _log10p1(x: np.ndarray) -> np.ndarray:
    with np.errstate(invalid='ignore', divide='ignore'):
        return np.log10(x + 1)


# Y-axis scales offered in the daily time-series plot of the website.
# label -> (transform applied to the data, y-axis title)
SCALES: Dict[str, Tuple[Callable[[np.ndarray], np.ndarray], str]] = {
    'Linear': (_identity, 'mm'),
    'Square root': (_sqrt, 'sqrt mm'),
    'Logarithmic': (_log10p1, 'log10(mm + 1)'),  # 0 mm maps to 0
}


def compact_daily_x(
    fig: go.Figure,
    trace_indices: List[int],
    index: pd.DatetimeIndex
) -> Optional[pd.DatetimeIndex]:
    """Replace the dates of daily traces by a start date and a time step, if possible.

    Plotly stores every date as a ~30-character string, which is most of the size of
    the HTML files. A regular daily series can instead be defined by ``x0`` (first
    date) and ``dx`` (step, in milliseconds for date axes).

    Parameters
    ----------
    fig : plotly.graph_objects.Figure
        Figure to modify in place.
    trace_indices : list of int
        Traces whose ``x`` is ``index``.
    index : pandas.DatetimeIndex
        Dates of the traces.

    Returns
    -------
    pandas.DatetimeIndex or None
        The value to use as ``x`` when restyling these traces: ``None`` (Plotly then
        falls back to ``x0`` and ``dx``) if the index is a gap-free daily series, or
        ``index`` itself (and the traces are left unchanged) otherwise.
    """
    steps = np.diff(index.values)
    is_regular_daily = (
        len(index) > 1
        and not index.hasnans
        and (steps == np.timedelta64(1, 'D')).all()
    )
    if not is_regular_daily:
        return index
    for idx in trace_indices:
        fig.data[idx].update(x=None, x0=index[0], dx=86_400_000)  # 1 day in ms
    return None


def add_scaled_traces(fig: go.Figure, trace_indices: List[int]) -> Dict[str, List[int]]:
    """Append hidden copies of some traces, transformed to every non-linear scale.

    The copies are appended at the end of ``fig.data`` (so the index of the existing
    traces does not change) with ``visible=False``. Plotly's legend ignores traces with
    ``visible=False``, so toggling a legend group does not reveal them.

    Parameters
    ----------
    fig : plotly.graph_objects.Figure
        Figure to modify in place.
    trace_indices : list of int
        Indices of the traces (in linear scale) to copy. Their ``y`` values are
        transformed with the functions in ``SCALES``; NaN stay NaN.

    Returns
    -------
    dict
        Scale label -> trace indices, in the same order as ``trace_indices``.
        ``'Linear'`` maps to the original traces.
    """
    scaled = {}
    for label, (transform, _) in SCALES.items():
        if label == 'Linear':
            scaled[label] = list(trace_indices)
            continue
        scaled[label] = []
        for idx in trace_indices:
            trace = fig.data[idx]
            copy = type(trace)(trace)
            copy.update(
                y=transform(np.asarray(trace.y, dtype=float)),
                visible=False
            )
            fig.add_trace(copy)
            scaled[label].append(len(fig.data) - 1)
    return scaled


def create_scale_buttons(fig: go.Figure, scaled: Dict[str, List[int]]) -> List[Dict]:
    """Buttons that switch the y-axis scale of the daily plot by trace visibility.

    Each button shows the traces of one scale (with the visibility the linear traces
    had when the figure was created, e.g. ``'legendonly'`` for simulations) and hides
    the rest. The buttons change no data, so they do not interfere with the buttons
    that change the data of the traces (meteorology).

    Parameters
    ----------
    fig : plotly.graph_objects.Figure
        Figure containing the traces.
    scaled : dict
        Output of ``add_scaled_traces``.

    Returns
    -------
    list of dict
        One button per scale, to be used in ``layout.updatemenus``.
    """
    default_visible = [
        True if fig.data[idx].visible is None else fig.data[idx].visible
        for idx in scaled['Linear']
    ]
    target_indices = [idx for indices in scaled.values() for idx in indices]
    buttons = []
    for label, (_, axis_title) in SCALES.items():
        visible = []
        for other in scaled:
            if other == label:
                visible += default_visible
            else:
                visible += [False] * len(scaled[other])
        buttons.append(
            dict(
                label=label,
                method='update',
                args=[
                    {'visible': visible},
                    {'yaxis.type': 'linear', 'yaxis.title.text': axis_title},
                    target_indices
                ]
            )
        )
    return buttons


def scale_legend_script(scaled: Dict[str, List[int]]) -> str:
    """JavaScript that keeps the legend on/off state when the y-axis scale changes.

    Plotly buttons are static, so a scale button resets the visibility of the daily
    traces to their defaults. This script (to be passed as ``post_script`` to
    ``plotly.io.to_html``) remembers the visibility of the traces of the active scale
    after every legend click, and re-applies it to the traces of the new scale after
    a scale button is clicked. It only works in the exported HTML, not in notebooks.

    Parameters
    ----------
    scaled : dict
        Output of ``add_scaled_traces``.

    Returns
    -------
    str
        JavaScript code. ``{plot_id}`` is replaced by Plotly with the id of the plot.
    """
    script = """
    (function() {
        var gd = document.getElementById('{plot_id}');
        var groups = __GROUPS__;  // scale label -> trace indices (same order)
        if (!gd || !gd.on) { return; }
        var visibility = function(i) {
            var v = gd.data[i].visible;
            return v === undefined ? true : v;
        };
        var current = 'Linear';
        var saved = groups[current].map(visibility);

        // legend clicks restyle the traces: remember the state of the active scale
        gd.on('plotly_restyle', function() {
            saved = groups[current].map(visibility);
        });

        // a scale button has just shown its traces with the default visibility:
        // apply the remembered state instead
        gd.on('plotly_buttonclicked', function(event) {
            var label = event.button.label;
            if (!Object.prototype.hasOwnProperty.call(groups, label)) { return; }
            current = label;
            Plotly.restyle(gd, {visible: saved.slice()}, groups[label]);
        });
    })();
    """
    return script.replace('__GROUPS__', json.dumps(scaled))
