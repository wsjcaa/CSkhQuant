# -*- coding: utf-8 -*-
"""
多进程数据导入工作模块
解决 xtdata.download_history_data() 阻塞导致 UI 无响应的问题

使用多进程而非多线程的原因：
1. xtquant API 调用可能是 CPU 密集型或有 GIL 限制
2. 独立进程可以被强制终止，避免卡死
3. 进程间通过队列通信，完全不阻塞主进程
"""

import multiprocessing as mp
from multiprocessing import Process, Queue
import time
from typing import List, Dict, Optional
import traceback


def _download_worker(task_queue: Queue, result_queue: Queue, progress_queue: Queue):
    """
    工作进程：从任务队列获取任务，下载数据，返回结果

    Args:
        task_queue: 任务队列，格式 {'stock': str, 'period': str, 'start': str, 'end': str}
        result_queue: 结果队列，返回下载的数据或错误信息
        progress_queue: 进度队列，用于向主进程报告状态

    性能优化 v3.1.3:
    - 使用线程池并行获取复权数据（4倍提速）
    - 优化数据合并逻辑
    """
    try:
        # 在子进程中导入 xtquant（避免序列化问题）
        from xtquant import xtdata
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import pandas as pd

        progress_queue.put({'type': 'status', 'msg': '工作进程已启动，xtquant 加载成功'})

        while True:
            try:
                # 非阻塞获取任务，超时 1 秒
                task = task_queue.get(timeout=1)
            except:
                # 队列为空，检查是否有退出信号
                continue

            # 退出信号
            if task is None:
                progress_queue.put({'type': 'status', 'msg': '工作进程收到退出信号'})
                break

            stock = task['stock']
            period = task['period']
            start_date = task['start']
            end_date = task['end']
            task_id = task.get('task_id', 0)
            dividend_types = task.get('dividend_types')
            if isinstance(dividend_types, str):
                dividend_types = [dividend_types]
            if dividend_types is not None:
                valid_dividend_types = {'front', 'back', 'front_ratio', 'back_ratio'}
                dividend_types = [div_type for div_type in dividend_types if div_type in valid_dividend_types]
                if not dividend_types:
                    dividend_types = []
            if period == 'tick' and dividend_types is None:
                dividend_types = []

            # v3.1.6: 内存优化 - 使用 try-finally 确保释放 DataFrame
            df = None
            data_none = None
            df_dict = None
            records = 0

            try:
                # 下载数据到本地（这是最可能阻塞的操作）
                xtdata.download_history_data(
                    stock,
                    period=period,
                    start_time=start_date,
                    end_time=end_date,
                    incrementally=True
                )

                # 获取不复权数据（基础数据）
                data_none = xtdata.get_market_data_ex(
                    field_list=[],  # 获取所有字段
                    stock_list=[stock],
                    period=period,
                    start_time=start_date,
                    end_time=end_date,
                    dividend_type='none',
                    fill_data=True
                )

                if stock in data_none and data_none[stock] is not None and len(data_none[stock]) > 0:
                    df = data_none[stock].copy()
                    records = len(df)

                    if dividend_types is None:
                        dividend_types = ['front', 'back', 'front_ratio', 'back_ratio']

                    def fetch_dividend_data(div_type):
                        """并行获取单个复权数据（带重试机制）"""
                        max_retries = 3
                        for attempt in range(max_retries):
                            try:
                                data_adj = xtdata.get_market_data_ex(
                                    field_list=['time', 'open', 'high', 'low', 'close'],
                                    stock_list=[stock],
                                    period=period,
                                    start_time=start_date,
                                    end_time=end_date,
                                    dividend_type=div_type,
                                    fill_data=True
                                )

                                if stock in data_adj and data_adj[stock] is not None:
                                    df_adj = data_adj[stock]
                                    
                                    # 重命名复权字段
                                    rename_map = {
                                        'open': f'open_{div_type}',
                                        'high': f'high_{div_type}',
                                        'low': f'low_{div_type}',
                                        'close': f'close_{div_type}'
                                    }
                                    df_adj = df_adj.rename(columns=rename_map)

                                    # 只保留复权字段
                                    adj_columns = list(rename_map.values())
                                    if df_adj.empty:
                                        return pd.DataFrame(index=df.index, columns=adj_columns)
                                    return df_adj[adj_columns]
                                
                                # 如果返回None或空数据，可能是暂时的，尝试重试（仅在非最后一次尝试时）
                                if attempt < max_retries - 1:
                                    time.sleep(0.5 * (attempt + 1))
                                    continue
                                adj_columns = [f'open_{div_type}', f'high_{div_type}', f'low_{div_type}', f'close_{div_type}']
                                return pd.DataFrame(index=df.index, columns=adj_columns)
                                    
                            except Exception as e:
                                # 如果出错，重试
                                if attempt < max_retries - 1:
                                    time.sleep(0.5 * (attempt + 1))
                                else:
                                    adj_columns = [f'open_{div_type}', f'high_{div_type}', f'low_{div_type}', f'close_{div_type}']
                                    return pd.DataFrame(index=df.index, columns=adj_columns)
                        return None

                    if dividend_types:
                        with ThreadPoolExecutor(max_workers=4) as executor:
                            futures = {executor.submit(fetch_dividend_data, div_type): div_type
                                       for div_type in dividend_types}

                            for future in as_completed(futures):
                                div_type = futures[future]
                                try:
                                    df_adj = future.result()
                                    if df_adj is not None:
                                        df = df.merge(df_adj, left_index=True, right_index=True, how='left')
                                        del df_adj
                                except Exception:
                                    pass

                    # 将 DataFrame 转换为字典格式（便于进程间传递）
                    df_dict = {
                        'data': df.to_dict('list'),
                        'index': df.index.tolist(),
                        'columns': df.columns.tolist()
                    }

                result_queue.put({
                    'success': True,
                    'stock': stock,
                    'period': period,
                    'task_id': task_id,
                    'records': records,
                    'df_dict': df_dict,
                })

                progress_queue.put({
                    'type': 'progress',
                    'task_id': task_id,
                    'stock': stock,
                    'period': period,
                    'records': records
                })

            except Exception as e:
                result_queue.put({
                    'success': False,
                    'stock': stock,
                    'period': period,
                    'task_id': task_id,
                    'error': str(e),
                    'traceback': traceback.format_exc()
                })

                progress_queue.put({
                    'type': 'error',
                    'task_id': task_id,
                    'stock': stock,
                    'period': period,
                    'error': str(e)
                })
            finally:
                # v3.1.6: 显式释放内存，防止泄漏
                if df is not None:
                    del df
                if data_none is not None:
                    del data_none
                if df_dict is not None:
                    del df_dict
                import gc
                gc.collect()

    except ImportError as e:
        progress_queue.put({
            'type': 'fatal',
            'msg': f'无法导入 xtquant 模块: {e}'
        })
    except Exception as e:
        progress_queue.put({
            'type': 'fatal',
            'msg': f'工作进程异常: {e}\n{traceback.format_exc()}'
        })


class MultiProcessImporter:
    """
    多进程数据导入器

    使用方法:
        importer = MultiProcessImporter(num_workers=2)
        importer.start()

        # 添加任务
        for stock in stocks:
            importer.add_task(stock, period, start_date, end_date)

        # 循环处理结果（非阻塞）
        while not importer.is_done():
            result = importer.get_result(timeout=0.1)
            if result:
                # 处理结果...
            progress = importer.get_progress(timeout=0.1)
            if progress:
                # 更新UI...

        importer.stop()
    """

    def __init__(self, num_workers: int = 1, timeout_per_task: float = 120.0):
        """
        Args:
            num_workers: 工作进程数量
                - 1: 单进程，最稳定（推荐，避免并发写入冲突）
                - 2: 双进程，速度更快但可能有数据库写入冲突
                - 3-4: 多进程，更快但可能有 MiniQMT 连接冲突

        性能优化 v3.1.5: 默认使用1个工作进程，避免并发写入冲突
        配合 INSERT OR REPLACE 机制，单进程也有很好的性能
        """
        self.num_workers = num_workers
        self.timeout_per_task = timeout_per_task

        self.task_queue: Optional[Queue] = None
        self.result_queue: Optional[Queue] = None
        self.progress_queue: Optional[Queue] = None

        self.workers: List[Process] = []
        self.pending_tasks = 0
        self.completed_tasks = 0
        self._task_id = 0
        self._is_running = False

    def start(self):
        """启动工作进程"""
        if self._is_running:
            return

        # 使用 spawn 方式创建进程（Windows 兼容）
        ctx = mp.get_context('spawn')

        self.task_queue = ctx.Queue()
        self.result_queue = ctx.Queue()
        self.progress_queue = ctx.Queue()

        for i in range(self.num_workers):
            worker = ctx.Process(
                target=_download_worker,
                args=(self.task_queue, self.result_queue, self.progress_queue),
                name=f'ImportWorker-{i}'
            )
            worker.daemon = True  # 主进程退出时自动终止
            worker.start()  #此处应为start
            self.workers.append(worker)

        self._is_running = True

    def add_task(self, stock: str, period: str, start_date: str, end_date: str, dividend_types: Optional[List[str]] = None):
        """添加下载任务"""
        if not self._is_running:
            raise RuntimeError("Importer not started")

        self._task_id += 1
        self.task_queue.put({
            'stock': stock,
            'period': period,
            'start': start_date,
            'end': end_date,
            'task_id': self._task_id,
            'dividend_types': dividend_types
        })
        self.pending_tasks += 1

    def get_result(self, timeout: float = 0.1) -> Optional[Dict]:
        """
        非阻塞获取结果

        Returns:
            结果字典或 None（如果没有结果）
        """
        if not self._is_running or self.result_queue is None:
            return None

        try:
            result = self.result_queue.get(timeout=timeout)
            self.completed_tasks += 1
            self.pending_tasks -= 1
            return result
        except:
            return None

    def get_progress(self, timeout: float = 0.01) -> Optional[Dict]:
        """
        非阻塞获取进度信息

        Returns:
            进度字典或 None
        """
        if not self._is_running or self.progress_queue is None:
            return None

        try:
            return self.progress_queue.get(timeout=timeout)
        except:
            return None

    def get_all_progress(self) -> List[Dict]:
        """获取所有待处理的进度信息"""
        progress_list = []
        while True:
            p = self.get_progress(timeout=0.001)
            if p is None:
                break
            progress_list.append(p)
        return progress_list

    def is_done(self) -> bool:
        """检查是否所有任务都已完成"""
        return self.pending_tasks <= 0

    def stop(self, timeout: float = 5.0):
        """停止所有工作进程"""
        if not self._is_running:
            return

        # 发送退出信号
        for _ in self.workers:
            try:
                self.task_queue.put(None)
            except:
                pass

        # 等待进程结束
        for worker in self.workers:
            worker.join(timeout=timeout)
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=1)

        self.workers.clear()
        self._is_running = False

        # 清理队列
        self.task_queue = None
        self.result_queue = None
        self.progress_queue = None

    def force_stop(self):
        """强制终止所有进程（用于取消操作）"""
        for worker in self.workers:
            if worker.is_alive():
                worker.terminate()

        # 等待终止完成
        for worker in self.workers:
            worker.join(timeout=2)
            if worker.is_alive():
                worker.kill()  # 强制杀死

        self.workers.clear()
        self._is_running = False

    @property
    def is_running(self) -> bool:
        return self._is_running


def dict_to_dataframe(df_dict: Dict):
    """
    将序列化的字典转换回 DataFrame

    Args:
        df_dict: {'data': dict, 'index': list, 'columns': list}

    Returns:
        pandas.DataFrame
    """
    import pandas as pd

    if df_dict is None:
        return None

    df = pd.DataFrame(df_dict['data'])
    df.index = df_dict['index']
    return df
