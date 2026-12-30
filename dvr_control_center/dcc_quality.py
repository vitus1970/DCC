"""One H.264 delivery pipeline; original archive exports are not modified."""
PROFILES = {'hd': (1920,1080,850), 'sd': (640,360,180), 'eco': (480,270,45)}
def video_args(profile, codec, width, height, fps, live=False):
    w,h,k = PROFILES[profile]
    if profile=='eco' and live:k=12
    if profile != 'eco' and codec == 'h264' and 0 < width <= w and 0 < height <= h:
        return ['-c:v','copy']
    # Preserve aspect ratio, do not upscale. Limit bitrate (VBV), not a network guarantee.
    scale=f"scale=w=min({w}\\,iw):h=min({h}\\,ih):force_original_aspect_ratio=decrease:force_divisible_by=2"
    filters=scale + (',fps=2' if live and profile=='eco' and fps>2 else '')
    return ['-c:v','libx264','-preset','veryfast' if profile=='eco' else 'ultrafast','-tune','zerolatency','-threads','2',
            '-vf',filters,'-pix_fmt','yuv420p','-g',str(max(1,round(min(fps,2) if live and profile=='eco' else fps))),
            '-b:v',f'{k}k','-maxrate',f'{k}k','-bufsize',f'{2*k}k']
