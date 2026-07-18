import sys; sys.path.insert(0,'src')
from image_phase.video_sampler import VideoSampler

demo = 'test/image_poc/demo_assets/demo_video.mp4'
sampler = VideoSampler(sample_fps=8.0)
result = sampler.sample(demo, progress=False)
print('時間     R       S       亮度    邊緣')
prev_R, prev_S = None, None
for f in result.sampled_frames:
    s = f.sampler_result.summary()
    dR = abs(f.phase_result.R - prev_R) if prev_R else 0
    dS = abs(f.phase_result.S - prev_S) if prev_S else 0
    print(f"{f.timestamp_sec:.2f}s  {f.phase_result.R:.4f}  {f.phase_result.S:.4f}  "
          f"bright={s['brightness_mean']:.3f}  edge={s['edge_mean']:.3f}  "
          f"dR={dR:.4f}  dS={dS:.4f}")
    prev_R, prev_S = f.phase_result.R, f.phase_result.S
