"""Cached SVG rendering; short release-only indicator repaint timer."""
from pathlib import Path
from time import monotonic
from input_model import pressure, projection
try:
    from PySide6 import QtCore as C, QtGui as G, QtWidgets as W, QtSvg as S
except ImportError:
    from PyQt6 import QtCore as C, QtGui as G, QtWidgets as W, QtSvg as S
SHELLS = {'Preto Ônix':'#292d37','Branco Polar':'#e5e8ef','Azul Oceano':'#2864bc','Rosa Sakura':'#e89bbc','Roxo Nebulosa':'#8056ba','Cinza Titânio':'#777f8d','Verde Esmeralda':'#278b72','Vermelho Racing':'#c83245'}
class Preview(W.QWidget):
    def __init__(self):
        super().__init__(); self.template=Path(__file__).with_name('controller.svg').read_text(); self.shell=G.QColor(SHELLS['Preto Ônix']); self.color=G.QColor('#00BFEF'); self.brightness=75; self.confirmed=None; self.draft=False; self.key=None; self.pix=None; self.axes={}; self.keys=set(); self.extra_map={}; self.setMinimumSize(120,100); self.setSizePolicy(W.QSizePolicy.Policy.Expanding,W.QSizePolicy.Policy.Expanding)
        self.indicator_release={}
        self.indicator_frame=C.QTimer(self); self.indicator_frame.setSingleShot(True); self.indicator_frame.setInterval(33); self.indicator_frame.timeout.connect(self.update)
    def reset_input_fade(self):
        self.indicator_frame.stop(); self.indicator_release.clear(); self.update()
    def sizeHint(self):
        return C.QSize(520,320)
    def minimumSizeHint(self):
        return C.QSize(120,100)
    def set_shell(self,c):
        if c.isValid(): self.shell=c; self.update()
    def set_confirmed(self,val):
        self.confirmed=val; self.update()
    def set_input(self,axes,keys):
        if axes==self.axes and keys==self.keys:return
        now=monotonic()
        for ac,bc in [(2,312),(5,313)]:
            before=pressure(self.axes,self.keys,ac,bc); after=pressure(axes,keys,ac,bc)
            if after:self.indicator_release.pop(ac,None)
            elif before:self.indicator_release[ac]=now
        self.axes=axes; self.keys=keys; self.update()
    def set_extra_map(self,mapping):
        if mapping!=self.extra_map:self.extra_map=dict(mapping); self.update()
    def paintEvent(self,event):
        if self.draft: led=self.color; brightness=self.brightness
        elif self.confirmed: led=G.QColor('#'+self.confirmed[:6]); brightness=int(self.confirmed[10:12],16)*100/255
        else: led=G.QColor('#555d68'); brightness=0
        dpr=self.devicePixelRatioF(); key=(self.width(),self.height(),dpr,self.shell.name(),led.name(),brightness)
        if key!=self.key:
            b=max(0,min(1,brightness/100)); colors={'LIGHT':self.shell.lighter(155).name(),'BASE':self.shell.name(),'DARK':self.shell.darker(185).name(),'DEEP':self.shell.darker(300).name(),'LED':led.name(),'HALO':str(.18*b),'BLEED':str(.32*b),'OPACITY':str(b),'SHINE':str(.48*b)}
            text=self.template
            # Static body cache; moving caps drawn separately below.
            import re
            text=re.sub(r'(<g id="(?:left|right)_stick">).*?</g>',r'\1</g>',text)
            for k,v in colors.items():text=text.replace('@'+k+'@',v)
            renderer=S.QSvgRenderer(C.QByteArray(text.encode())); size=C.QSize(max(1,round(self.width()*dpr)),max(1,round(self.height()*dpr))); img=G.QPixmap(size); img.fill(C.Qt.GlobalColor.transparent)
            painter=G.QPainter(img); painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
            ratio=1110/872; w=min(size.width(),size.height()*ratio); h=w/ratio; unit=w/1110; renderer.render(painter,C.QRectF((size.width()-w)/2,(size.height()-h)/2+104*unit,w,768*unit)); painter.end(); img.setDevicePixelRatio(dpr); self.pix=img; self.key=key
        painter=G.QPainter(self); painter.drawPixmap(0,0,self.pix); painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        scale=min(self.width()/1110,self.height()/872); painter.translate((self.width()-1110*scale)/2,(self.height()-872*scale)/2); painter.scale(scale,scale); painter.translate(-145,-24)
        # Projected hinged trigger, clipped above the approved shoulder contour.
        # At rest nothing is drawn; the cached body and shoulder remain unchanged.
        now=monotonic()
        for ac,bc,mirror,label in [(2,312,False,'LT'),(5,313,True,'RT')]:
            p=pressure(self.axes,self.keys,ac,bc)
            if p:
                height,alpha=projection(p)
                painter.save()
                if mirror:painter.translate(1400,0); painter.scale(-1,1)
                clip=G.QPainterPath(C.QPointF(298,88)); clip.lineTo(552,88); clip.lineTo(552,164); clip.lineTo(522,149); clip.quadTo(503,136,489,138); clip.cubicTo(389,148,310,195,301,232); clip.closeSubpath()
                painter.setClipPath(clip); painter.setOpacity(alpha)
                painter.translate(390,199); painter.scale(1.55,1.55*height); painter.translate(-390,-199)
                shape=G.QPainterPath(C.QPointF(351,200)); shape.cubicTo(343,182,344,153,356,137); shape.quadTo(365,130,380,132); shape.lineTo(402,140); shape.quadTo(415,153,417,171); shape.lineTo(422,200); shape.closeSubpath()
                glass=G.QLinearGradient(345,132,420,199)
                for pos,col in [(0,G.QColor(146,157,172,195)),(.35,G.QColor(75,84,97,195)),(.72,G.QColor(22,28,38,225)),(1,G.QColor(79,90,106,180))]:glass.setColorAt(pos,col)
                painter.setBrush(G.QBrush(glass)); painter.setPen(G.QPen(G.QColor(148,162,180,210),2)); painter.drawPath(shape)
                inner=G.QPainterPath(C.QPointF(360,184)); inner.quadTo(351,159,365,143); inner.lineTo(391,150); inner.lineTo(405,187); inner.closeSubpath()
                painter.setPen(C.Qt.PenStyle.NoPen); painter.setBrush(G.QColor(12,18,26,115)); painter.drawPath(inner)
                tint=G.QColor(led); tint.setAlpha(round(125*brightness/100)); painter.setPen(G.QPen(tint,3)); painter.drawLine(C.QPointF(360,181),C.QPointF(405,187)); painter.restore()
            if p:indicator_alpha=1.
            elif ac in self.indicator_release:
                indicator_alpha=max(0.,1.-(now-self.indicator_release[ac])/.12)
                if not indicator_alpha:self.indicator_release.pop(ac,None); continue
                if self.isVisible() and not self.indicator_frame.isActive():self.indicator_frame.start()
            else:continue
            painter.save(); painter.setOpacity(indicator_alpha); x=390 if not mirror else 1010
            font=painter.font(); font.setPixelSize(29); painter.setFont(font); painter.setPen(G.QColor('#a5f3fc')); painter.drawText(C.QRectF(x-100,28,200,38),C.Qt.AlignmentFlag.AlignCenter,f'{label} {round(p*100)}%')
            painter.setPen(C.Qt.PenStyle.NoPen); painter.setBrush(G.QColor(10,15,22,180)); painter.drawRoundedRect(C.QRectF(x-60,72,120,6),2,2); painter.setBrush(G.QColor('#54dfff')); painter.drawRoundedRect(C.QRectF(x-60,72,120*p,6),2,2); painter.restore()
        def axis(code):return max(-1,min(1,self.axes.get(code,0)/32767))
        def cap(x,y,ax,ay,pressed):
            import math
            dx,dy=axis(ax),axis(ay)
            magnitude=min(1,math.hypot(dx,dy))
            if math.hypot(dx,dy)>1:
                length=math.hypot(dx,dy); dx/=length; dy/=length
            cx,cy=x+dx*22,y+dy*22
            # Fixed pivot, moving cap, exposed shaft and direction-dependent shading.
            painter.save()
            painter.setPen(C.Qt.PenStyle.NoPen)
            painter.setBrush(G.QColor(0,0,0,95))
            painter.drawEllipse(C.QPointF(cx+3-dx*4,cy+7-dy*4),57,55)
            # Flared glossy skirt, bounded by the existing inner RGB ring.
            # Previous radius 36 was hidden under the cap (radius 54).
            bx,by=x+dx*5,y+dy*5
            painter.save()
            cavity=G.QPainterPath(); cavity.addEllipse(C.QPointF(x,y),66,66)
            painter.setClipPath(cavity)
            shaft=G.QRadialGradient(C.QPointF(bx,by),63,C.QPointF(bx-dx*18-9,by-dy*18-12))
            for pos,color in [(0,'#555a65'),(.40,'#343943'),(.63,'#12151c'),(.80,'#080a0e'),(.91,'#363b45'),(1,'#090b10')]:shaft.setColorAt(pos,G.QColor(color))
            painter.setBrush(G.QBrush(shaft)); painter.drawEllipse(C.QPointF(bx,by),61,61)
            if magnitude>0.001:
                # Specular crescent on the exposed side, opposite the moving cap.
                theta=math.degrees(math.atan2(dy,-dx))
                painter.setBrush(C.Qt.BrushStyle.NoBrush)
                rect=C.QRectF(bx-56,by-56,112,112)
                painter.setPen(G.QPen(G.QColor(165,177,194,round(155*magnitude)),5))
                painter.drawArc(rect,round((theta-48)*16),96*16)
                painter.setPen(G.QPen(G.QColor(220,229,242,round(190*magnitude)),1.6))
                painter.drawArc(rect,round((theta-30)*16),60*16)
                tint=G.QColor(led); tint.setAlpha(round(125*magnitude*max(0,min(1,brightness/100))))
                painter.setPen(G.QPen(tint,3)); painter.drawArc(C.QRectF(bx-59,by-59,118,118),round((theta-55)*16),110*16)
            painter.restore()
            painter.translate(cx,cy)
            angle=math.degrees(math.atan2(dy,dx)) if magnitude else 0
            painter.rotate(angle); painter.scale(1-.17*magnitude,1); painter.rotate(-angle)
            side=G.QLinearGradient(-42,-48,40,55)
            side.setColorAt(0,G.QColor('#555965')); side.setColorAt(.42,G.QColor('#20232b')); side.setColorAt(1,G.QColor('#090b10'))
            painter.setBrush(G.QBrush(side)); painter.setPen(G.QPen(G.QColor('#54dfff' if pressed else '#11131a'),4))
            painter.drawEllipse(C.QPointF(-dx*5,-dy*5+5),55,55)
            rim=G.QRadialGradient(-15-dx*10,-19-dy*10,80)
            for pos,color in [(0,'#747984'),(.38,'#4b505b'),(.76,'#252832'),(.94,'#11131a'),(1,'#484d57')]:rim.setColorAt(pos,G.QColor(color))
            painter.setBrush(G.QBrush(rim)); painter.setPen(G.QPen(G.QColor('#54dfff' if pressed else '#22252d'),3)); painter.drawEllipse(C.QPointF(0,0),54,54)
            dish=G.QRadialGradient(dx*8,dy*8,48)
            for pos,color in [(0,'#292c35'),(.48,'#383c46'),(.84,'#555963'),(1,'#252832')]:dish.setColorAt(pos,G.QColor(color))
            painter.setBrush(G.QBrush(dish)); painter.setPen(G.QPen(G.QColor('#565b66'),1.5)); painter.drawEllipse(C.QPointF(0,0),43,43)
            painter.setBrush(C.Qt.BrushStyle.NoBrush); painter.setPen(G.QPen(G.QColor(210,218,235,65),1.6)); painter.drawArc(C.QRectF(-49,-49,98,98),35*16,115*16)
            painter.restore()
        cap(414,355,0,1,317 in self.keys); cap(848,510,3,4,318 in self.keys)
        painter.setBrush(G.QColor(80,215,255,65)); painter.setPen(G.QPen(G.QColor('#54dfff'),5))
        for code,x,y,r in [(304,997,427,40),(305,1062,354,40),(307,915,354,40),(308,985,280,40),(314,619,332,25),(315,789,332,25),(316,703,253,48)]:
            if code in self.keys:painter.drawEllipse(C.QPointF(x,y),r,r)
        for code,x,y in [(544,557,478),(545,557,582),(546,505,530),(547,609,530)]:
            if code in self.keys or (code==544 and axis(17)<-.5) or (code==545 and axis(17)>.5) or (code==546 and axis(16)<-.5) or (code==547 and axis(16)>.5):
                painter.drawRoundedRect(C.QRectF(x-17,y-17,34,34),7,7)
        # Highlight follows the actual shoulder silhouette, not a floating rectangle.
        for code,mirror in [(310,False),(311,True)]:
            if code in self.keys:
                painter.save()
                if mirror:painter.translate(1400,0); painter.scale(-1,1)
                path=G.QPainterPath(C.QPointF(301,232)); path.cubicTo(310,195,389,148,489,138); path.quadTo(503,136,522,149); path.lineTo(551,164); path.cubicTo(460,167,365,183,301,244); path.closeSubpath()
                painter.drawPath(path); painter.restore()
        for name,y in [('T',375),('FN',435)]:
            if self.extra_map.get(name) in self.keys:painter.drawRoundedRect(C.QRectF(672,y-18,62,36),18,18)
        painter.end()

