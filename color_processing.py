"""Vectorised equivalents of the controller's existing screen-colour maths."""
import colorsys
import numpy as np


def dominant_color(image):
    pixels=np.asarray(image,dtype=np.float64).reshape(-1,3)
    rgb=pixels/255.0
    maximum=rgb.max(axis=1);minimum=rgb.min(axis=1);delta=maximum-minimum
    saturation=np.divide(delta,maximum,out=np.zeros_like(delta),where=maximum!=0)
    good=maximum>=.035
    colorful=good&(saturation>=.16)
    if colorful.sum()/max(1,len(pixels))>=.018 and colorful.any():
        data=rgb[colorful];values=maximum[colorful];sat=saturation[colorful];d=delta[colorful]
        rc=(values-data[:,0])/d;gc=(values-data[:,1])/d;bc=(values-data[:,2])/d
        hue=np.where(data[:,0]==values,bc-gc,np.where(data[:,1]==values,2+rc-bc,4+gc-rc))
        hue=(hue/6)%1
        bins=(hue*24).astype(np.int32)%24
        weights=(sat**1.7)*(.20+values)
        winner=int(np.bincount(bins,weights=weights,minlength=24).argmax())
        selected=np.minimum((bins-winner)%24,(winner-bins)%24)<=1
        average=(pixels[colorful][selected]*weights[selected,None]).sum(axis=0)/weights[selected].sum()
        h,s,v=colorsys.rgb_to_hsv(*(average/255))
        mapped=colorsys.hsv_to_rgb(h,min(1,max(.48,s*1.48)),min(1,max(.16,v*1.16+.035)))
        return tuple(round(float(c)*255) for c in mapped)
    neutral=good&~colorful
    if neutral.any():
        weights=.12+maximum[neutral]
        return tuple(int(round(float(v))) for v in (pixels[neutral]*weights[:,None]).sum(axis=0)/weights.sum())
    return (0,0,0)


def analyse_sample(image,algorithm,ignore_dark,fallback):
    if algorithm=='Доминирующий цвет':return dominant_color(image)
    data=np.asarray(image)
    if algorithm=='Цвет по краям':
        h,w=data.shape[:2];y,x=np.ogrid[:h,:w]
        pixels=data[(x<5)|(y<5)|(x>=w-5)|(y>=h-5)]
    else:pixels=data.reshape(-1,3)
    if ignore_dark:pixels=pixels[pixels.max(axis=1)>12]
    if not len(pixels):return tuple(fallback) if ignore_dark else (0,0,0)
    return tuple(int(round(float(c))) for c in pixels.mean(axis=0))
