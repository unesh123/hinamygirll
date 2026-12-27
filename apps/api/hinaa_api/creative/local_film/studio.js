// Fixed drawing primitives only. No user or model code runs in the browser.
(plan => {
  const canvas=document.createElement('canvas'), c=canvas.getContext('2d',{alpha:false});
  const ratio=plan.draft?1:2;
  canvas.width=540*ratio;canvas.height=960*ratio;
  document.body.style.margin='0';document.body.append(canvas);
  const pi=Math.PI, tau=pi*2, sin=Math.sin, cos=Math.cos;
  const clamp=x=>Math.min(1,Math.max(0,x)), smooth=x=>clamp(x)**2*(3-2*clamp(x));
  const fill=(color,x,y,w,h)=>{c.fillStyle=color;c.fillRect(x,y,w,h)};
  const oval=(color,x,y,w,h=w)=>{c.beginPath();c.ellipse(x,y,w,h,0,0,tau);c.fillStyle=color;c.fill()};
  const round=(color,x,y,w,h,r)=>{c.beginPath();c.roundRect(x,y,w,h,r);c.fillStyle=color;c.fill()};
  function line(color,l,...pts){
    c.beginPath();for(let j=0;j<pts.length;j+=2)c.lineTo(pts[j],pts[j+1]);
    c.lineWidth=l;c.strokeStyle=color;c.lineCap='round';c.stroke();
  }
  function gradient(...colors){
    const g=c.createLinearGradient(0,0,0,960);
    colors.forEach((v,i)=>g.addColorStop(i/(colors.length-1),v));return g;
  }
  function mix(a,b,p){return 'rgb('+a.map((x,i)=>Math.round(x+(b[i]-x)*p)).join(',')+')'}
  function glow(x,y,r,col){
    const g=c.createRadialGradient(x,y,0,x,y,r);g.addColorStop(0,col);g.addColorStop(1,'#ffa44900');
    fill(g,x-r,y-r,r*2,r*2);
  }
  const noise=x=>{const n=sin(x*197.28)*16542;return n-Math.floor(n)};
  const type=(text,y,w,size,color,face='Arial')=>{
    c.font='900 '+size+'px '+face+', sans-serif';c.textAlign='center';c.textBaseline='middle';
    const m=c.measureText(text);
    const width=Math.max(m.width,m.actualBoundingBoxLeft+m.actualBoundingBoxRight,1);
    c.save();c.translate(270,y);const k=Math.min(1,w/width);c.scale(k,k);
    c.fillStyle=color;c.fillText(text,0,0);c.restore();
    return Math.min(width,w);
  };
  const mode=plan.setting, ref=plan.reference, pace=ref?.pace||1;
  function landscape(t,p,idx){
    const night=mode==='space'||mode==='city',rain=mode==='rain',sea=mode==='sea',green=mode==='meadow';
    const light=night?0:green||sea?1:rain?.23:mode==='sunset'?1-p:p;
    const sky=gradient(mix([13,19,55],[55,132,191],light),
      mix([64,63,111],[254,168,121],light),mix([225,114,109],[255,225,146],light),
      '#ffa56b','#423462');
    fill(green?gradient('#4483c9','#9ae6f1','#ffedbd'):sea?gradient('#316bb6','#80d5eb','#f8e4bd'):
      night?gradient('#080e2e','#353074','#ed8079'):rain?gradient('#142849','#6f88a2','#142342'):sky,0,0,540,960);
    c.save();c.translate(270,474);c.scale(1+p*.12,1+p*.12);c.translate(-270,-474);
    c.globalAlpha=1-light;
    for(let j=0;j<130;j++)oval('#ffffffbb',noise(j)*540,noise(j+731)*560,.35+noise(j+1)*(1+sin(t+j)*.4));
    c.globalAlpha=1;
    const sx=night?360:272+36*(p-.5),sy=night?213:sea||green?240:530-277*smooth(light);
    if(!rain){
      glow(sx,sy,245,night?'#aaaaff66':'#ffb950ef');
      glow(sx,sy,119,'#fff1aaa0');
      oval(night?'#fff1d6':'#fffad2',sx,sy,night?71:52);
      if(night)for(let j=0;j<12;j++)oval('#d3bc9d66',sx+78*(noise(j+71)-.5),sy+86*(noise(j+21)-.5),3+noise(j+33)*10);
    }
    if(!night)for(let j=0;j<15;j++){
      const y=90+noise(j+33)*405, x=((noise(j+1)*940+t*(4+j%4)*pace)%940)-210;
      oval('#ffe0cf40',x,y,30+noise(j+20)*130,2+j%5);
      oval('#fff7d64a',x+20,y-5,17+noise(j+20)*59,3);
    }
    if(sea||plan.water){
      fill(sea?gradient('#104587','#338cc4','#124283','#092340'):gradient('#75446b','#ce8175','#4b466f','#131b39'),0,451,540,560);
      for(let j=0;j<430;j++){
        const y=456+noise(j+2)*550,x=540*noise(j)+18*sin(j+t*1.8);
        oval(Math.abs(x-sx)<30+noise(j+5)*92?'#fff5b98f':'#8bffee56',x,y,2+noise(j+42)*21,.4+noise(j+1)*1.6);
      }
    }else if(mode==='city'||rain){
      for(let j=0;j<3;j++)for(let k=-1;k<13;k++){
        const x=52*k-10*p*(1+j), y=335+134*j+noise(k+j*4)*189;
        fill(['#414168','#222b55','#0f1838'][j],x,y,53,970-y);
        for(let q=0;q<30;q++)if(noise(q+k*9+j)>.49)fill(noise(q)>.4?'#ffd682':'#75cacc',x+6+q%3*15,y+13+Math.floor(q/3)*22,7,10);
      }
      if(rain)for(let j=0;j<155;j++){
        const y=(noise(j)*1010+t*(390+noise(j)*123))%1010,x=noise(j+91)*630-y*.09;
        line('#c3e6fe75',1,x,y,x-2,y+17);
      }
    }else{
      for(let j=0;j<5;j++){
        const v=green?25:61;
        c.beginPath();c.moveTo(-10,970);
        for(let x=-10;x<=554;x+=2){
          const a=x+33*p*(1+j)+j*245;
          const y=451+82*j+v*(.6*sin(a/83)+.4*cos(a/52)+.25*sin(a/31))
            +(green?0:9*sin(a/12)+4*sin(a/5)+1.8*sin(a));
          c.lineTo(x,y);
        }
        c.lineTo(554,980);c.closePath();
        c.fillStyle=(green?['#83b588','#609a72','#368360','#17564b','#123d37']:
          ['#aa6680','#774f72','#503e64','#292e52','#141e39'])[j];c.fill();
        if(!green && j<3)glow(sx,sy+70,215-j*30,'#ffbb664a');
      }
      for(let j=0;j<42;j++){
        const x=noise(j)*600-18-p*32,y=748+noise(j+23)*180;
        if(green){
          const a=x+5*sin(j+t*3);
          line('#419662',2,x,y+72,a,y);
          for(let k=0;k<8;k++)oval('#ffd74d',a+7*cos(k*pi/4),y+7*sin(k*pi/4),4);
          oval('#653421',a,y,5);
        }else if(mode!=='space'){
          const r=27+noise(j+55)*85;
          for(let k=0;k<5;k++){
            c.beginPath();c.moveTo(x,y-r+k*r*.17);c.lineTo(x-r*(.11+k*.03),y-r*.6+k*r*.17);
            c.lineTo(x+r*(.11+k*.03),y-r*.6+k*r*.17);c.fillStyle='#111932';c.fill();
          }
        }
      }
      if(!night&&!green){
        for(let j=0;j<5;j++){
          const x=32+t*39+j*31,y=292+sin(j)*21+cos(t+j)*7,wing=sin(j+t*5)*5;
          line('#362e47',1.9,x-9,y-wing,x,y+3,x+9,y-wing);
        }
      }
    }
    c.restore();
    if(ref)fill(ref.palette[idx]+'22',0,0,540,960);
  }
  function actor(t,a,action,accent){
    const dance=action==='dance';
    const bounce=action==='jump'?sin(pi*a)*(mode==='paper'?55:134):action==='walk'||dance?Math.abs(sin(t*8))*15:0;
    const base=mode==='paper'?633:585;
    const x=270+44*sin(t*1.5),y=base-bounce;
    oval('#0b123d60',x,base+95,68-bounce*.22,10);
    c.save();c.translate(x,y);
    c.rotate(action==='spin'?smooth(a)*tau:(dance?.23:.075)*sin(t*(dance?10:3)));
    const dark='#141e37',rim='#4e6386',lid=action==='sleep'||t%2.5<.11;
    for(const side of [-1,1]){
      const step=action==='walk'||dance?sin(t*8)*side*20:0;
      line(dark,17,side*21,52,side*30+step,83-Math.max(0,step));
      round('#f5f8fa',side*30+step-17,77-Math.max(0,step),34,15,7);
      const high=action==='jump'||(side===1&&action==='wave');
      const handY=dance?sin(t*10)*side*54:high?-37+sin(t*10)*16:39+sin(t*5)*8;
      line(dark,14,side*32,13,side*56,16,side*77,handY);
      oval(accent,side*77,handY,13);
    }
    round(dark,-45,-10,90,76,23);round('#faf3dd',-39,-7,78,64,21);
    round(accent,-24,14,48,25,9);oval(dark,9,26,5);
    c.translate(0,-46+4*sin(t*4));c.rotate(action==='look'?.28*sin(t*3):action==='sleep'?.21:0);
    line(rim,5,0,-47,8,-73);oval(accent,8,-73,10);
    round(dark,-73,-54,146,105,39);round('#fefbf2',-68,-50,136,94,34);
    round(dark,-57,-40,114,74,29);
    for(const side of [-1,1])oval('#7dfbdd',side*24+7*sin(t*2),-10,8,lid?1.6:13);
    c.beginPath();c.arc(0,6,12,.28,2.86);c.strokeStyle='#fff';c.lineWidth=3;c.stroke();c.restore();
  }
  window.paint=frame=>{
    c.setTransform(ratio,0,0,ratio,0,0);
    const idx=plan.shots.findIndex(s=>frame<s.end),shot=plan.shots[idx];
    const a=(frame-shot.start)/(shot.end-shot.start),t=frame/30;
    const accent=ref?.palette[idx]||'#ffc658';
    if(mode==='paper'){
      fill('#f4f1e8',0,0,540,960);
      for(let k=0;k<38;k++){
        const x=noise(k)*540,y=noise(k+62)*960;
        oval(accent+'75',x,y+8*sin(t+k),3+noise(k+21)*6);
      }
      c.save();c.translate(270,310);c.rotate((idx-1)*.065+sin(t*pace)*.023);
      round(accent,-205,-120,428,267,20);
      round('#151e38',-214,-134,428,267,20);
      fill('#ffd34d',-54,-153,108,39);
      c.restore();
    }else landscape(t,frame/(plan.frames-1),idx);
    if(plan.robot)actor(t,a,shot.move,'#ffad36');
    if(plan.captions && shot.text && shot.text.trim()){
      const words=shot.text.split(/\s+/), rows=[];
      if(mode==='paper'){
        const parts=words.length<=3?words:[words.slice(0,Math.ceil(words.length/2)).join(' '),words.slice(Math.ceil(words.length/2)).join(' ')];
        parts.forEach((part,k)=>{
          const q=smooth((a-k*.09)*5+.18);
          c.save();
          c.translate((idx%2?1:-1)*(1-q)*93,0);c.globalAlpha=q;
          type(part.toUpperCase(),310+(k-(parts.length-1)/2)*69,365,69,k===idx%parts.length?'#ffdc4a':'#fffef8','Impact');
          c.restore();
        });
        return;
      }
      c.font='900 33px Arial';
      for(const w of words){
        const j=rows.length-1;
        if(j<0||c.measureText(rows[j]+' '+w).width>399)rows.push(w);
        else rows[j]+=' '+w;
      }
      const h=Math.min(43,165/rows.length);
      // Clear native controls when played in the narrow mobile chat card.
      const cy=plan.robot ? 143 : 694;
      const fly=1-smooth(a*6);
      const center=cy+fly*13;
      const height=h*rows.length+35;
      round('#101933de',37,center-height/2,466,height,21);
      rows.forEach((r,k)=>type(r,center+(k-(rows.length-1)/2)*h,410,h*.76,'#fffaf0'));
      round(accent,62,center+height/2-9,Math.max(6,416*a),3,2);
    }
  };
})
