"""Pure input projection; no device I/O."""
STANDARD={304,305,306,307,308,309,310,311,312,313,314,315,316,317,318,544,545,546,547}
def pressure(axes,keys,axis,button):
    if axis not in axes:return float(button in keys)
    v=max(0.,min(1.,(axes[axis]+32767)/65534))
    return 0. if v<.015 else v

def projection(p):
    p=max(0.,min(1.,p))
    return p, p # projected height and opacity, both tied to real pressure

def mapping_allowed(code,mapping,name):
    return code not in STANDARD and all(k==name or v!=code for k,v in mapping.items())
