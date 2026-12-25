"""Bounded local CPU benchmark. Reports aggregate timings, never desktop images."""
import base64
import io
import json
import time
from pathlib import Path
import mss
from PIL import Image,ImageStat
from color_tools import ColorTools
from color_processing import analyse_sample


def run(mode,seconds=4,fps=20):
    frames=0;preview_at=0;cpu_start=time.process_time();wall_start=time.perf_counter()
    with mss.MSS() as screen:
        while time.perf_counter()-wall_start<seconds:
            started=time.perf_counter();shot=screen.grab(screen.monitors[1])
            image=Image.frombytes('RGB',shot.size,shot.bgra,'raw','BGRX')
            if mode=='before':
                sample=image.copy();sample.thumbnail((120,68));ColorTools.analyse_screen_color(sample)
                for i in range(5):ImageStat.Stat(sample.crop((i*sample.width//5,0,(i+1)*sample.width//5,sample.height))).mean
            else:
                sample=image.resize((120,68),Image.Resampling.BOX)
                analyse_sample(sample,'Доминирующий цвет',True,[255,255,255])
            if mode!='preview_off' and started-preview_at>.25:
                image.thumbnail((500,268));buffer=io.BytesIO();image.save(buffer,format='JPEG',quality=72);base64.b64encode(buffer.getvalue());preview_at=started
            frames+=1;time.sleep(max(0,1/fps-(time.perf_counter()-started)))
    wall=time.perf_counter()-wall_start;cpu=time.process_time()-cpu_start
    return dict(frames=frames,fps=round(frames/wall,1),cpu_ms_per_frame=round(cpu*1000/frames,2),cpu_one_core_percent=round(cpu/wall*100,1))


if __name__=='__main__':
    result={mode:run(mode) for mode in ('before','preview_on','preview_off')}
    result['cpu_ms_reduction_percent']=round((1-result['preview_off']['cpu_ms_per_frame']/result['before']['cpu_ms_per_frame'])*100,1)
    path=Path(__file__).parent/'qa'/'performance.json';path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
