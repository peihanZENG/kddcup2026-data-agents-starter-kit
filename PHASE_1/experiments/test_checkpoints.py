from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from checkpoints import run, write_json
from data_agent_baseline.config import AppConfig, DatasetConfig, RunConfig
from data_agent_baseline.run.runner import _stop_worker, _write_task_outputs


class CheckpointsTest(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = AppConfig(dataset=DatasetConfig(self.root / "input"),
                             run=RunConfig(self.root / "output", max_workers=1))
        self.tasks = ["task_1", "task_2"]
        for task in self.tasks:
            (self.cfg.dataset.root_path / task).mkdir(parents=True)

    def fake(self, *, task_id, config, run_output_dir):
        item = _write_task_outputs(task_id, run_output_dir, {
            "task_id": task_id, "succeeded": True,
            "answer": {"columns": ["value"], "rows": [[1], [None]]}})
        write_json(item.task_output_dir / "timing.json", {"wall_seconds": 1})
        return item

    def test_resume(self):
        def interrupt(**kwargs):
            self.fake(**kwargs)
            if kwargs["task_id"] == "task_2":
                raise InterruptedError

        with patch("checkpoints.run_single_task", side_effect=interrupt):
            with self.assertRaises(InterruptedError):
                run(self.cfg, "exp", self.tasks)
        with patch("checkpoints.run_single_task", side_effect=self.fake) as execute:
            root = run(self.cfg, "exp", self.tasks, resume=True)
            self.assertEqual(execute.call_args.kwargs["task_id"], "task_2")
            run(self.cfg, "exp", self.tasks, resume=True)
            self.assertEqual(execute.call_count, 1)
        (root / "task_1" / "prediction.csv").write_text("value\n2\n")
        with self.assertRaises(ValueError):
            run(self.cfg, "exp", self.tasks, resume=True)

    def test_changed_input_or_model(self):
        with patch("checkpoints.run_single_task", side_effect=self.fake):
            run(self.cfg, "exp", self.tasks)
        with self.assertRaises(ValueError):
            run(replace(self.cfg, agent=replace(self.cfg.agent, max_steps=2)),
                "exp", self.tasks, resume=True)
        (self.cfg.dataset.root_path / "task_1" / "task.json").write_text("{}")
        with self.assertRaises(ValueError):
            run(self.cfg, "exp", self.tasks, resume=True)

    def test_cleanup(self):
        worker = Mock()
        worker.terminate.side_effect = PermissionError
        worker.is_alive.side_effect = [True, False]
        _stop_worker(worker)
        worker.kill.assert_not_called()
        worker.is_alive.side_effect = None
        worker.is_alive.return_value = True
        worker.kill.side_effect = PermissionError
        with self.assertRaises(RuntimeError):
            _stop_worker(worker)
        worker.kill.assert_called_once()
