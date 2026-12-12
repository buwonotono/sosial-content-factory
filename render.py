"""Basic local renderer. Input JSON plan; never uploads or publishes."""
import argparse,json,subprocess,tempfile,os,textwrap,shutil,math
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,ImageOps

def run(*args):
    subprocess.run(args,check=True,stdout=subprocess.DEVNULL)

def ff(*args):
    run('ffmpeg','-hide_banner','-loglevel','error','-y','-threads','2',*map(str,args))

def has_audio(src):
    return bool(subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=index','-of','csv=p=0',str(src)]).strip())

def graphic(scene,w,h,fontpath,overlay=False):
    bg=Image.new('RGBA',(w,h),(0,0,0,0) if overlay else (20,27,37,255))
    if scene['type']=='photo':
        with Image.open(scene['source']) as im:
            img=ImageOps.contain(ImageOps.exif_transpose(im).convert('RGBA'),(w,h),Image.Resampling.LANCZOS)
            bg.alpha_composite(img,((w-img.width)//2,(h-img.height)//2))
    txt=str(scene.get('text','')).strip()
    if not txt:return bg
    d=ImageDraw.Draw(bg)
    size=int(w*.063); maxwidth=int(w*.78)
    while size>=16:
        f=ImageFont.truetype(fontpath,size)
        lines=[]
        for para in txt.splitlines():
            line=''
            for word in para.split():
                candidate=(line+' '+word).strip()
                if d.textlength(candidate,font=f)>maxwidth and line:lines.append(line);line=word
                else:line=candidate
            lines.append(line)
        if max([d.textlength(l,font=f) for l in lines] or [0])<=maxwidth and len(lines)*size*1.3<h*.28:break
        size-=2
    else:raise ValueError('Overlay text too long; shorten it.')
    lineh=int(size*1.3); pad=int(w*.033); bh=lineh*len(lines)+2*pad
    position=scene.get('position','center' if scene['type']=='card' else 'lower')
    cy=int(h*{'upper':.25,'center':.5,'lower':.68}.get(position,.68)); y=cy-bh//2
    d.rounded_rectangle((int(w*.075),y,int(w*.925),y+bh),radius=pad,fill=(12,18,27,215))
    for i,line in enumerate(lines):d.text((w//2,y+pad+i*lineh),line,font=f,fill='white',anchor='mt')
    return bg

def main():
    p=argparse.ArgumentParser();p.add_argument('plan');p.add_argument('output');a=p.parse_args()
    plan=json.loads(Path(a.plan).read_text());out=Path(a.output).resolve();scenes=plan['scenes'];w=int(plan.get('width',1080));h=int(plan.get('height',1920))
    if not scenes or not(320<=w<=2160 and 320<=h<=3840 and w%2==0 and h%2==0):raise ValueError('Invalid scenes or dimensions')
    font=plan.get('font') or next((x for x in ['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf','/usr/share/fonts/truetype/lato/Lato-Bold.ttf'] if os.path.isfile(x)),None)
    if not font:raise ValueError('Set font to an accessible TTF path')
    if out.suffix.lower()=='.png':
        if len(scenes)!=1 or scenes[0]['type'] not in ('photo','card'):raise ValueError('PNG requires one photo/card scene')
        graphic(scenes[0],w,h,font).convert('RGB').save(out);return
    if out.suffix.lower()!='.mp4':raise ValueError('Choose .png or .mp4')
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp); clips=[]
        for i,s in enumerate(scenes):
            typ=s['type']; dur=float(s.get('duration',4)); start=float(s.get('start',0))
            if not math.isfinite(dur) or not 0<dur<=180 or not math.isfinite(start) or start<0:raise ValueError('Invalid timing')
            png=tmp/f'{i}.png';clip=tmp/f'{i}.mp4'
            if typ=='video':
                src=Path(s['source']).resolve(); graphic(s,w,h,font,True).save(png)
                inp=['-ss',str(start),'-i',str(src),'-loop','1','-framerate','30','-i',str(png)]
                aud='0:a:0' if has_audio(src) else '2:a:0'
                if aud=='2:a:0':inp+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
                filt=f'[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x141b25,setsar=1,fps=30[base];[base][1:v]overlay=0:0:shortest=1[v]'
                maps=['-filter_complex_threads','1','-filter_complex',filt,'-map','[v]','-map',aud]
            elif typ in ('card','photo'):
                graphic(s,w,h,font).convert('RGB').save(png)
                inp=['-loop','1','-framerate','30','-i',str(png),'-f','lavfi','-i','anullsrc=r=48000:cl=stereo'];maps=['-map','0:v','-map','1:a','-vf','setsar=1']
            else:raise ValueError('Unknown scene type')
            ff(*inp,*maps,'-t',dur,'-c:v','libx264','-threads','2','-preset','fast','-crf','20','-pix_fmt','yuv420p','-r','30','-c:a','aac','-ar','48000','-ac','2','-af','apad','-shortest',clip)
            clips.append(clip)
        listing=tmp/'concat.txt';listing.write_text(''.join(f"file '{p.name}'\n" for p in clips))
        ff('-f','concat','-safe','0','-i',listing,'-c','copy','-movflags','+faststart',out)
if __name__=='__main__':main()
