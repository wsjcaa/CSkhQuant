# -*- coding: utf-8 -*-
"""
BaoStock 多进程下载工作模块

目标：
- 参考 duckdb_storage/import_worker.py 的 MultiProcessImporter 设计
- 将 baostock 请求放到子进程执行，主进程负责写入 DuckDB（避免并发写库冲突）
- Windows 使用 spawn 方式创建进程

注意：
- BaoStock 有每日请求上限（10万）。请求计数与限流在主线程中控制（见 viewer.py 的 BaoStockRequestTracker）
"""

from __future__ import annotations

import multiprocessing as mp
from multiprocessing import Process, Queue
from typing import Dict, Optional, List
import time
import traceback


def _fetch_kline_once(bs, stock: str, period: str, start_date: str, end_date: str, adjustflag: str):
    """在子进程内执行单次 baostock K线查询，返回 DataFrame（含 time 列）。"""
    import pandas as pd

    if period == "1d":
        fields = "date,code,open,high,low,close,preclose,volume,amount"
        frequency = "d"
    else:
        # 当前 UI 仅支持 5m；保持与 viewer.py 一致
        fields = "date,time,code,open,high,low,close,volume,amount"
        frequency = "5"

    rs = bs.query_history_k_data_plus(
        stock,
        fields,
        start_date=start_date,
        end_date=end_date,
        frequency=frequency,
        adjustflag=adjustflag,
    )

    if rs.error_code != "0":
        raise RuntimeError(rs.error_msg or rs.error_code)

    data_list = []
    while (rs.error_code == "0") & rs.next():
        data_list.append(rs.get_row_data())

    if not data_list:
        return pd.DataFrame()

    df = pd.DataFrame(data_list, columns=rs.fields)

    # 统一生成 time 列（datetime64）
    if period == "1d":
        df["time"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    else:
        if "time" in df.columns:
            # baostock 5分钟返回的时间格式如 "20250306093500000" (YYYYMMDDHHMMSSsss)
            # 我们先截取前14位 (YYYYMMDDHHMMSS)，然后解析
            time_str_series = df["time"].astype(str).str.slice(0, 14)
            df["time"] = pd.to_datetime(time_str_series, format="%Y%m%d%H%M%S", errors="coerce")
        else:
            df["time"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")

    df = df.dropna(subset=["time"])
    return df


def _prepare_base_df(df):
    """清洗基础行情数据（不复权）。"""
    import pandas as pd

    if df is None or df.empty:
        return pd.DataFrame()

    df = df.copy()

    # 兼容 preclose -> preClose（DuckDB schema 使用 preClose）
    if "preclose" in df.columns and "preClose" not in df.columns:
        df["preClose"] = df["preclose"]

    # 转数值列
    for col in ["open", "high", "low", "close", "preClose", "volume", "amount"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    keep_cols = ["time", "open", "high", "low", "close", "preClose", "volume", "amount"]
    df = df[[c for c in keep_cols if c in df.columns]]
    df = df.sort_values("time")
    return df


def _merge_adjusted(base_df, adj_df, suffix: str):
    """将复权(open/high/low/close)并入基础行情。"""
    import pandas as pd

    if base_df is None or base_df.empty:
        return base_df
    if adj_df is None or adj_df.empty:
        return base_df

    adj_df = adj_df.copy()
    for col in ["open", "high", "low", "close"]:
        if col in adj_df.columns:
            adj_df[col] = pd.to_numeric(adj_df[col], errors="coerce")

    rename_map = {
        "open": f"open_{suffix}",
        "high": f"high_{suffix}",
        "low": f"low_{suffix}",
        "close": f"close_{suffix}",
    }
    adj_df = adj_df.rename(columns=rename_map)
    adj_cols = ["time"] + list(rename_map.values())
    adj_df = adj_df[[c for c in adj_cols if c in adj_df.columns]]
    merged = base_df.merge(adj_df, on="time", how="left")
    return merged


def _baostock_download_worker(task_queue: Queue, result_queue: Queue, progress_queue: Queue):
    """子进程 worker：登录 baostock，执行任务，返回序列化 DataFrame。"""
    try:
        import baostock as bs

        lg = bs.login()
        if lg.error_code != "0":
            progress_queue.put({"type": "fatal", "msg": f"BaoStock登录失败: {lg.error_msg}"})
            return

        progress_queue.put({"type": "status", "msg": "BaoStock 工作进程已启动"})

        while True:
            try:
                task = task_queue.get(timeout=1)
            except Exception:
                continue

            if task is None:
                break

            stock_code = task["stock_code"]
            bs_code = task["bs_code"]
            period = task["period"]
            start_date = task["start_date"]
            end_date = task["end_date"]
            task_id = task.get("task_id", 0)

            df_out = None
            try:
                # 不复权(3) + 前复权(2) + 后复权(1)
                base_raw = _fetch_kline_once(bs, bs_code, period, start_date, end_date, "3")
                base_df = _prepare_base_df(base_raw)

                if base_df is None or base_df.empty:
                    df_out = None
                else:
                    front_raw = _fetch_kline_once(bs, bs_code, period, start_date, end_date, "2")
                    back_raw = _fetch_kline_once(bs, bs_code, period, start_date, end_date, "1")
                    merged = _merge_adjusted(base_df, front_raw, "front")
                    merged = _merge_adjusted(merged, back_raw, "back")
                    merged = merged.drop_duplicates(subset=["time"], keep="last").sort_values("time")
                    df_out = merged

                df_dict = None
                records = 0
                if df_out is not None and len(df_out) > 0:
                    # 进程间传输：用 dict-of-lists + 简单 index（避免依赖索引名）
                    records = int(len(df_out))
                    df_dict = {
                        "data": df_out.to_dict("list"),
                        "index": list(range(len(df_out))),
                    }

                result_queue.put(
                    {
                        "success": True,
                        "task_id": task_id,
                        "stock_code": stock_code,
                        "period": period,
                        "records": records,
                        "df_dict": df_dict,
                    }
                )
                progress_queue.put(
                    {
                        "type": "progress",
                        "task_id": task_id,
                        "stock_code": stock_code,
                        "period": period,
                        "records": records,
                    }
                )
            except Exception as e:
                result_queue.put(
                    {
                        "success": False,
                        "task_id": task_id,
                        "stock_code": stock_code,
                        "period": period,
                        "error": str(e),
                        "traceback": traceback.format_exc(),
                    }
                )
                progress_queue.put(
                    {
                        "type": "error",
                        "task_id": task_id,
                        "stock_code": stock_code,
                        "period": period,
                        "error": str(e),
                    }
                )
            finally:
                if df_out is not None:
                    try:
                        del df_out
                    except Exception:
                        pass

        try:
            bs.logout()
        except Exception:
            pass

    except ImportError as e:
        progress_queue.put({"type": "fatal", "msg": f"无法导入 baostock 模块: {e}"})
    except Exception as e:
        progress_queue.put({"type": "fatal", "msg": f"工作进程异常: {e}\n{traceback.format_exc()}"})


class MultiProcessBaoStockImporter:
    """
    BaoStock 多进程下载器（主进程调度 + 子进程下载）

    使用方式与 MultiProcessImporter 类似：
        importer = MultiProcessBaoStockImporter(num_workers=2)
        importer.start()
        importer.add_task(stock_code, bs_code, period, start, end)
        while not importer.is_done(): ...
        importer.stop()
    """

    def __init__(self, num_workers: int = 2, timeout_per_task: float = 120.0):
        self.num_workers = int(max(1, num_workers))
        self.timeout_per_task = float(timeout_per_task)

        self.task_queue: Optional[Queue] = None
        self.result_queue: Optional[Queue] = None
        self.progress_queue: Optional[Queue] = None

        self.workers: List[Process] = []
        self.pending_tasks = 0
        self.completed_tasks = 0
        self._task_id = 0
        self._is_running = False

    def start(self):
        if self._is_running:
            return

        ctx = mp.get_context("spawn")
        self.task_queue = ctx.Queue()
        self.result_queue = ctx.Queue()
        self.progress_queue = ctx.Queue()

        for i in range(self.num_workers):
            worker = ctx.Process(
                target=_baostock_download_worker,
                args=(self.task_queue, self.result_queue, self.progress_queue),
                name=f"BaoStockWorker-{i}",
            )
            worker.daemon = True
            worker.start()
            self.workers.append(worker)

        self._is_running = True

    def add_task(self, stock_code: str, bs_code: str, period: str, start_date: str, end_date: str) -> int:
        if not self._is_running or self.task_queue is None:
            raise RuntimeError("Importer not started")

        self._task_id += 1
        self.task_queue.put(
            {
                "stock_code": stock_code,
                "bs_code": bs_code,
                "period": period,
                "start_date": start_date,
                "end_date": end_date,
                "task_id": self._task_id,
            }
        )
        self.pending_tasks += 1
        return self._task_id

    def get_result(self, timeout: float = 0.1) -> Optional[Dict]:
        if not self._is_running or self.result_queue is None:
            return None
        try:
            result = self.result_queue.get(timeout=timeout)
            self.completed_tasks += 1
            self.pending_tasks -= 1
            return result
        except Exception:
            return None

    def get_progress(self, timeout: float = 0.01) -> Optional[Dict]:
        if not self._is_running or self.progress_queue is None:
            return None
        try:
            return self.progress_queue.get(timeout=timeout)
        except Exception:
            return None

    def is_done(self) -> bool:
        return self.pending_tasks <= 0

    def stop(self, timeout: float = 5.0):
        if not self._is_running:
            return

        # 发退出信号
        for _ in self.workers:
            try:
                self.task_queue.put(None)
            except Exception:
                pass

        for worker in self.workers:
            worker.join(timeout=timeout)
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=1)

        self.workers.clear()
        self._is_running = False
        self.task_queue = None
        self.result_queue = None
        self.progress_queue = None

    def force_stop(self):
        for worker in self.workers:
            if worker.is_alive():
                try:
                    worker.terminate()
                except Exception:
                    pass
        for worker in self.workers:
            try:
                worker.join(timeout=2)
            except Exception:
                pass
        self.workers.clear()
        self._is_running = False

    @property
    def is_running(self) -> bool:
        return self._is_running

