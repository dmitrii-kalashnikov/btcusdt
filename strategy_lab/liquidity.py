"""Order book depth and spread per coin. Usage: python strategy_lab/liquidity.py DATA_DIR

DATA_DIR holds Binance daily bookDepth and aggTrades zips. Used 21-23 Dec 2026 depth and 22 Dec trades.
"""
import sys
import pandas as pd, numpy as np, glob, zipfile, os
from concurrent.futures import ProcessPoolExecutor
D = sys.argv[1] if len(sys.argv) > 1 else '.'
def rd(f):
    with zipfile.ZipFile(f) as z: return pd.read_csv(z.open(z.namelist()[0]))
def one(c):
    d=pd.concat([rd(f) for f in glob.glob(f'{D}/{c}USDT-bookDepth-*.zip')])
    n=lambda p:d[d.percentage.abs()==p].notional.median()/1e6
    a=rd(glob.glob(f'{D}/{c}USDT-aggTrades-*.zip')[0])
    f=a.is_buyer_maker.astype(bool); flip=(f!=f.shift())
    # buy price minus the adjacent sell price when the aggressor side flips within 1s
    dp=(a.price-a.price.shift())*np.where(f,-1,1); ok=flip&(a.transact_time.diff()<1000)
    return c,n(.2),n(1.),(dp[ok]/a.price[ok]).median()*1e4,(a.price*a.quantity).sum()/1e6
if __name__=='__main__':
    cs=sorted({os.path.basename(f).split('USDT')[0] for f in glob.glob(D+'/*')})
    with ProcessPoolExecutor(3) as e: print(pd.DataFrame(e.map(one,cs),columns='coin depth0.2%_$M depth1%_$M spread_bp vol_dec22_$M'.split()).sort_values('depth0.2%_$M',ascending=False).round(2).to_string(index=False))
