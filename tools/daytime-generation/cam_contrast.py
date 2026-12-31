"""Only native light lettering on light plates receives contrast. Preserve logo alpha and chromatic marks."""
from PIL import Image
import numpy as np
from scipy.ndimage import binary_dilation
# Inspected the original transparent CAM artwork and its actual white variant.
# The separate colored badges, rimmed brand lettering and other graphics need
# no monochrome treatment. Their internal white features are intentional.
LIGHT_TEXT={'Betacrypt','Bulcrypt','CCcam','Camd3','Constant-CW','CryptoGuard','DGCrypt','DOSCam','DRE-crypt','Dreamcrypt','Gbox','Mbox','Mgcamd','Nagravision','Panaccess','PowerVU','Scam','Sky-Pilot','TVkey','Tandberg','Verimatrix','Viaccess','Videoguard','Wicardd','Conax'}
def white(layer,name):
 a=np.array(layer.convert('RGBA'));before=a.copy();brand=name.removesuffix('-fs8.png')
 if brand.casefold() not in {x.casefold() for x in LIGHT_TEXT}:return layer.copy()
 rgb=a[:,:,:3].astype(float);alpha=a[:,:,3];l=rgb.mean(2);ch=rgb.max(2)-rgb.min(2)
 # Original anti-aliased neutral text strokes are connected to the bright
 # glyph cores; include the grey/blue fringe (especially Betacrypt B).
 # Don't include isolated low-alpha watermark shadows or chromatic artwork.
 eligible=(alpha>=60)&(ch<=45)&(l>=100)
 core=(alpha>=225)&(ch<=38)&(l>=175)
 mask=core | (binary_dilation(core,structure=np.ones((3,3),bool))&eligible)
 # The source B is a standalone native white glyph with known exact pixel
 # bounds. Keep its entire original alpha shape incl. the blue-grey thin outer stroke.
 if brand=='Betacrypt':
  roi=np.zeros(mask.shape,dtype=bool);roi[26:48,3:17]=True
  mask|=roi&(alpha>0)&(ch<=50)
 # Recolor the visible neutral glyph only, without modifying shape or alpha.
 a[mask,:3]=20
 assert np.array_equal(a[:,:,3],before[:,:,3])
 assert np.array_equal(a[~mask],before[~mask])
 return Image.fromarray(a,'RGBA')
