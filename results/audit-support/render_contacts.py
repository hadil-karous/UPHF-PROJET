from PIL import Image,ImageDraw
from pathlib import Path
base=Path('/repo/results/audit-support');pages=sorted((base/'slides').glob('slide-*.png'))
for start in range(0,len(pages),4):
 canvas=Image.new('RGB',(1800,1070),'#eef1f5');d=ImageDraw.Draw(canvas)
 for j,p in enumerate(pages[start:start+4]):
  im=Image.open(p);im.thumbnail((890,500));x=(j%2)*900;y=(j//2)*535
  canvas.paste(im,(x,y+22));d.text((x+10,y+3),'DIAPOSITIVE '+str(start+j+1),fill='black')
 canvas.save(base/('planche-slides-%02d.png'%(start//4+1)))
print('Contact sheets:',len(pages),'slides')
