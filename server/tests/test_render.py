from psc_mcp.models import JobSpec, ResourceSpec, JobAttributes
from psc_mcp import compute


def test_default_cpu_job_targets_rm_shared_no_gpu():
    script = compute.render_script(JobSpec(executable="hostname"))
    assert "#SBATCH --partition=RM-shared" in script
    assert "--gpus" not in script


def test_gpu_job_emits_type_qualified_flag():
    spec = JobSpec(
        executable="python train.py",
        resources=ResourceSpec(gpus=2, gpu_type="v100-32"),
        attributes=JobAttributes(queue_name="GPU-shared"),
    )
    script = compute.render_script(spec)
    assert "#SBATCH --gpus=v100-32:2" in script


def test_gpu_without_type_falls_back_to_plain_count():
    spec = JobSpec(executable="a.out", resources=ResourceSpec(gpus=1))
    assert "#SBATCH --gpus=1" in compute.render_script(spec)


def test_account_fallback_injected(monkeypatch):
    monkeypatch.setattr(compute.config, "default_account", lambda: "abc000000p")
    script = compute.render_script(JobSpec(executable="hostname"))
    assert "#SBATCH --account=abc000000p" in script
