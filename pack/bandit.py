"""Bandit v2 (speech, music and effects in film sound) cut down to its speech part, as one ONNX file.

Model: K. N. Watcharasupat, C.-W. Wu, I. Orife, "Remastering Divide and Remaster" (2024); code Apache 2.0, weights CC BY-SA 4.0
(zenodo.org/records/12701995). Changed here: speech part only, plain numbers in place of complex ones, the sound-to-spectrum
step left to the caller, and weights stored in half precision. The result is under CC BY-SA 4.0 as well.

  python bandit.py checkpoint-multi.ckpt speech.onnx
In : spec [batch, time, 1025, 2]   real and imaginary parts, 2048-point spectrum every 512 samples at 48 kHz, divided by the window's norm
Out: mask [batch, time, 1025, 2]   multiply by it (as complex numbers) to keep the speech
"""
import sys,re,tempfile,numpy as np,onnx,torch
from onnx import helper as h,numpy_helper as nh
from torch import nn
N,HZ,BANDS,EMB,RNN,MLP=1025,48000,64,128,256,512

def bands():
    nfft=2*(N-1); df=HZ/nfft; lo,hi=HZ/nfft,HZ/2; mult=2**(np.log2(hi/lo)/BANDS); midi=lambda f:12*(np.log2(f)-np.log2(440))+69
    c=440*2**((np.linspace(max(0,midi(lo)),midi(hi),BANDS)-69)/12); a,b=np.floor(c/mult/df).astype(int),np.ceil(c*mult/df).astype(int); fb=np.zeros((BANDS,N))
    for i in range(BANDS): fb[i,a[i]:b[i]+1]=1
    fb[0,:a[0]]=1; fb[-1,b[-1]+1:]=1; w=fb/fb.sum(0,keepdims=True); on=[np.flatnonzero(r) for r in fb]
    return [(int(i[0]),int(i[-1])+1) for i in on],[w[k,i[0]:i[-1]+1] for k,i in enumerate(on)]

class Turn(nn.Module):
    def __init__(s): super().__init__(); s.norm=nn.LayerNorm(EMB); s.rnn=nn.GRU(EMB,RNN,batch_first=True,bidirectional=True); s.fc=nn.Linear(2*RNN,EMB)
    def forward(s,z):   # z: [many, along, EMB]
        return z+s.fc(s.rnn(s.norm(z))[0])
class Speech(nn.Module):
    def __init__(s,layers=16):
        super().__init__(); s.spec,s.w=bands()
        s.inn=nn.ModuleList(nn.Sequential(nn.LayerNorm(2*(b-a)),nn.Linear(2*(b-a),EMB)) for a,b in s.spec); s.turns=nn.ModuleList(Turn() for _ in range(layers))
        s.out=nn.ModuleList(nn.Sequential(nn.LayerNorm(EMB),nn.Linear(EMB,MLP),nn.Tanh(),nn.Linear(MLP,4*(b-a)),nn.GLU(-1)) for a,b in s.spec)
    def forward(s,x):
        B,T=x.shape[0],x.shape[1]; z=torch.stack([m(x[:,:,a:b].reshape(B,T,2*(b-a))) for m,(a,b) in zip(s.inn,s.spec)],1)   # [B, band, T, EMB]
        for k,t in enumerate(s.turns):   # along time, then along the bands
            z=z.transpose(1,2).reshape(B*T,BANDS,EMB) if k%2 else z.reshape(B*BANDS,T,EMB); z=t(z); z=z.reshape(B,T,BANDS,EMB).transpose(1,2) if k%2 else z.reshape(B,BANDS,T,EMB)
        y=0
        for k,((a,b),m) in enumerate(zip(s.spec,s.out)):
            q=m(z[:,k]).reshape(B,T,b-a,2)*torch.tensor(s.w[k],dtype=torch.float32)[None,None,:,None]; y=y+nn.functional.pad(q,(0,0,a,N-b))
        return y
def load(path):
    c=torch.load(path,map_location='cpu',weights_only=True); d=c.get('state_dict',c); m=Speech(); own=m.state_dict(); got={}
    for k,v in d.items():
        k=k.replace('_orig_mod.','')
        if q:=re.search(r'band_split\.norm_fc_modules\.(\d+)\.combined\.(\d)\.(\w+)$',k): got[f'inn.{q[1]}.{q[2]}.{q[3]}']=v
        elif q:=re.search(r'tf_model\.seqband\.(\d+)\.(norm|rnn|fc)\.(\w+)$',k): got[f'turns.{int(q[1])//2}.{q[2]}.{q[3]}']=v
        elif q:=re.search(r'mask_estim\.speech\.norm_mlp\.(\d+)\.combined\.(\d)(?:\.(\d))?\.(\w+)$',k): got[f"out.{q[1]}.{ {('0',None):0,('1','0'):1,('2','0'):3}[(q[2],q[3])]}.{q[4]}"]=v
        elif q:=re.search(r'mask_estim\.speech\.freq_weights/(\d+)$',k): assert np.allclose(v.numpy(),m.w[int(q[1])],atol=1e-6),k
    assert set(got)==set(own),(sorted(set(own)-set(got))[:5],sorted(set(got)-set(own))[:5],[k for k in d][:40]); m.load_state_dict(got); return m.eval()
def half(src,dst):
    """Stores the big tables in half precision; they are widened again when the model loads."""
    m=onnx.load(src); g=m.graph; new=[]
    for t in g.initializer:
        if t.data_type==1 and np.prod(t.dims)>=256:
            a=nh.to_array(t); assert np.abs(a).max()<65000; name=t.name; t.CopyFrom(nh.from_array(a.astype(np.float16),name+'/half')); new.append(h.make_node('Cast',[name+'/half'],[name],to=1))
    for n in reversed(new): g.node.insert(0,n)
    onnx.save(m,dst); print(len(new),'tables')
if __name__=='__main__':
    m=load(sys.argv[1]); x=torch.randn(2,130,N,2)
    with tempfile.TemporaryDirectory() as d:
        torch.onnx.export(m,(x,),d+'/1.onnx',input_names=['spec'],output_names=['mask'],dynamic_axes={'spec':{0:'batch',1:'time'},'mask':{0:'batch',1:'time'}},opset_version=17,dynamo=False)
        half(d+'/1.onnx',sys.argv[2])
