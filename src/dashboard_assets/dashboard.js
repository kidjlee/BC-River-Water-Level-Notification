var MON=['','Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
var W=320,H=170,PL=36,PR=10,PT=12,PB=22;
function fmtDate(d){var p=d.split('-');return MON[+p[1]]+' '+(+p[2])+', '+p[0];}
function draw(wrap,range){
  var all=JSON.parse(wrap.dataset.series), gl=+wrap.dataset.gl, gh=+wrap.dataset.gh, unit=wrap.dataset.unit;
  // window by CALENDAR DAYS (not point count), so gaps don't drag in old dates
  var lastMs=new Date(all[all.length-1][0]+'T00:00:00Z').getTime();
  var cut=lastMs-(range-1)*86400000;
  var pts=all.filter(function(p){return new Date(p[0]+'T00:00:00Z').getTime()>=cut;});
  if(pts.length<2) pts=all.slice(-2);
  var n=pts.length;
  var ys=pts.map(function(p){return p[1];});
  var lo=Math.min.apply(null,ys.concat([gl])), hi=Math.max.apply(null,ys.concat([gh]));
  var pad=(hi-lo)*0.08||1; lo-=pad; hi+=pad; var span=(hi-lo)||1;
  var iw=W-PL-PR, ih=H-PT-PB;
  var X=function(i){return PL+(n===1?iw/2:(i/(n-1))*iw);};
  var Y=function(v){return PT+ih-((v-lo)/span)*ih;};
  var fmt=unit==='m'?function(v){return v.toFixed(3)+' m';}:function(v){return Math.round(v).toLocaleString()+' cms';};
  var sh=unit==='cms'?function(v){return Math.abs(v)>=1000?(v/1000).toFixed(1)+'k':''+Math.round(v);}:function(v){return v.toFixed(2);};
  var monthMode=range>60, s='';
  s+='<rect x="'+PL+'" y="'+Y(gh).toFixed(1)+'" width="'+iw+'" height="'+Math.max(Y(gl)-Y(gh),0).toFixed(1)+'" fill="#2e9e5b" opacity="0.14"/>';
  var lastX=-999,lastKey=null;
  for(var i=0;i<n;i++){var d=pts[i][0]; var key=monthMode?d.slice(0,7):d;
    if(key!==lastKey){lastKey=key; var xx=X(i);
      if(xx-lastX>=42){lastX=xx; var lbl=monthMode?MON[+d.slice(5,7)]:(+d.slice(5,7))+'/'+(+d.slice(8,10));
        s+='<line x1="'+xx.toFixed(1)+'" y1="'+PT+'" x2="'+xx.toFixed(1)+'" y2="'+(H-PB)+'" stroke="var(--line)"/>';
        s+='<text x="'+xx.toFixed(1)+'" y="'+(H-6)+'" class="ax" text-anchor="middle">'+lbl+'</text>';}}}
  s+='<text x="4" y="'+(Y(hi)+7).toFixed(0)+'" class="ax">'+sh(hi)+'</text>';
  s+='<text x="4" y="'+(PT+ih/2).toFixed(0)+'" class="ax">'+sh((hi+lo)/2)+'</text>';
  s+='<text x="4" y="'+Y(lo).toFixed(0)+'" class="ax">'+sh(lo)+'</text>';
  var gapMax=range>60?3:1.5, seg=[], segs=[];  // break the line across real data gaps
  for(var j=0;j<n;j++){
    if(j>0){var gd=(new Date(pts[j][0]+'T00:00:00Z')-new Date(pts[j-1][0]+'T00:00:00Z'))/86400000; if(gd>gapMax){segs.push(seg);seg=[];}}
    seg.push(X(j).toFixed(1)+','+Y(pts[j][1]).toFixed(1));
  }
  segs.push(seg);
  segs.forEach(function(sg){
    if(sg.length>1) s+='<polyline fill="none" stroke="#2563eb" stroke-width="1.8" stroke-linejoin="round" points="'+sg.join(' ')+'"/>';
    else if(sg.length===1){var xy=sg[0].split(','); s+='<circle cx="'+xy[0]+'" cy="'+xy[1]+'" r="1.8" fill="#2563eb"/>';}
  });
  s+='<line class="cross" y1="'+PT+'" y2="'+(H-PB)+'" stroke="var(--fg)" stroke-width="1.5" opacity="0"/>';
  s+='<circle class="cdot" r="5" fill="#2563eb" stroke="var(--card)" stroke-width="2" opacity="0"/>';
  s+='<rect class="hit" x="0" y="0" width="'+W+'" height="'+H+'" fill="transparent"/>';
  var svg=wrap.querySelector('svg'); svg.setAttribute('viewBox','0 0 '+W+' '+H); svg.innerHTML=s;
  svg._pts=pts.map(function(p,i){return [X(i),Y(p[1]),fmtDate(p[0]),fmt(p[1])];}); svg._W=W;
  var lo2=Math.min.apply(null,ys), hi2=Math.max.apply(null,ys);
  var label=range<=7?'last 7 days':range<=30?'last 30 days':'last year';
  wrap.querySelector('.crange').innerHTML=label+' · range '+fmt(lo2)+' – '+fmt(hi2)+' · <span class="muted">scrub to read a day</span>';
}
function scrub(svg,clientX){
  var pts=svg._pts; if(!pts) return; var r=svg.getBoundingClientRect(); var vx=(clientX-r.left)/r.width*svg._W;
  var best=0,bd=1e9; for(var i=0;i<pts.length;i++){var dx=Math.abs(pts[i][0]-vx); if(dx<bd){bd=dx;best=i;}}
  var p=pts[best], cross=svg.querySelector('.cross'), dot=svg.querySelector('.cdot'), tip=svg.parentNode.querySelector('.tip');
  cross.setAttribute('x1',p[0]); cross.setAttribute('x2',p[0]); cross.style.opacity=0.5;
  dot.setAttribute('cx',p[0]); dot.setAttribute('cy',p[1]); dot.style.opacity=1;
  tip.hidden=false; tip.innerHTML='<b>'+p[3]+'</b><br>'+p[2];
  var px=p[0]/svg._W*r.width; tip.style.left=Math.max(4,Math.min(px-tip.offsetWidth/2,r.width-tip.offsetWidth-4))+'px';
}
document.querySelectorAll('.chartwrap').forEach(function(wrap){
  var svg=wrap.querySelector('svg');
  draw(wrap,30);
  wrap.querySelectorAll('.rangebtns button').forEach(function(b){
    b.addEventListener('click',function(){
      wrap.querySelectorAll('.rangebtns button').forEach(function(x){x.classList.remove('on');});
      b.classList.add('on'); draw(wrap,+b.dataset.r);
    });
  });
  function end(){var c=svg.querySelector('.cross'),d=svg.querySelector('.cdot');if(c)c.style.opacity=0;if(d)d.style.opacity=0;wrap.querySelector('.tip').hidden=true;}
  svg.addEventListener('pointerdown',function(e){scrub(svg,e.clientX);});
  svg.addEventListener('pointermove',function(e){if(e.pressure>0||e.buttons)scrub(svg,e.clientX);else scrub(svg,e.clientX);});
  svg.addEventListener('pointerleave',end);
  svg.addEventListener('touchstart',function(e){scrub(svg,e.touches[0].clientX);},{passive:true});
  svg.addEventListener('touchmove',function(e){scrub(svg,e.touches[0].clientX);e.preventDefault();},{passive:false});
  svg.addEventListener('touchend',end);
});
