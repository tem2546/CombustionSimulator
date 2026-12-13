"""Time-history plots. Fixed efficiency is explicitly an assumption, not an inferred law."""
from matplotlib.figure import Figure
import numpy as np

BLUE='#2563ab'; GREEN='#16876a'; RED='#c3453b'; AMBER='#c17b11'


def history_plot(fig,result):
    fig.clear();axes=fig.subplots(3,2);d=result['data'];t=d['time_s'];b=result['inputs']
    curves=[('tank_MPa','chamber_MPa','exit_MPa'),('oxidizer_flow_kg_s','fuel_flow_kg_s'),
            ('oxidizer_used_kg','fuel_used_kg','oxidizer_remaining_kg'),('port_mm','throat_mm'),
            ('thrust_N',),('impulse_Ns',)]
    titles=['Tank, chamber and exit pressure','Instantaneous mass flow','Cumulative consumption and oxidizer remaining',
            'Port growth and throat erosion','Thrust history','Integrated impulse']
    units=['Pressure [MPa, absolute]','Mass flow [kg/s]','Mass [kg]','Diameter [mm]','Thrust [N]','Impulse [N s]']
    labels={'tank_MPa':'Tank','chamber_MPa':'Chamber','exit_MPa':'Exit','oxidizer_flow_kg_s':'Oxidizer',
            'fuel_flow_kg_s':'Fuel','oxidizer_used_kg':'Oxidizer used','fuel_used_kg':'Fuel used',
            'oxidizer_remaining_kg':'Oxidizer remaining','port_mm':'Port','throat_mm':'Throat',
            'thrust_N':'Model thrust','impulse_Ns':'Integrated impulse'}
    for ax,keys,title,unit in zip(axes.flat,curves,titles,units):
        for key,color in zip(keys,[BLUE,GREEN,AMBER]): ax.plot(t,d[key],color=color,label=labels[key],lw=1.7)
        ax.set(xlabel='Time [s]',ylabel=unit,title=title);ax.grid(alpha=.22);ax.legend(fontsize=8)
        ax.spines[['top','right']].set_visible(False)
    axes[2,0].axhline(b['target_average_N'],color=AMBER,linestyle=':',label='Target mean')
    axes[2,1].axhline(b['target_impulse_Ns'],color=RED,linestyle='--',label='Target impulse')
    axes[2,0].legend(fontsize=8);axes[2,1].legend(fontsize=8)
    fig.suptitle('SUBARU quasi-steady burn history | example/input model, not a firing measurement',fontsize=12,weight='bold')
    fig.subplots_adjust(left=.10,right=.98,bottom=.07,top=.90,wspace=.32,hspace=.62)


def efficiency_plot(fig,result):
    fig.clear();axes=fig.subplots(2,2);d=result['data'];b=result['inputs'];t=d['time_s']
    empirical=bool(result['eta_curve']);tag='Supplied calibration curve' if empirical else 'Constant input assumption'
    ax=axes[0,0];ax.plot(t,d['Lstar_m'],color=BLUE,label='Vc / At')
    ax.axhline(b['lstar_min_m'],color=RED,ls='--',label='Input L* minimum')
    ax.set(xlabel='Time [s]',ylabel='L* [m]',title='Characteristic chamber length');ax.legend(fontsize=8)
    ax=axes[0,1];ax.plot(t,d['eta_cstar'],color=GREEN,label=tag)
    ax.set(xlabel='Time [s]',ylabel='c* efficiency [-]',title='Efficiency used by the model')
    if not empirical:ax.set_ylim(max(0,b['eta_cstar']-.12),min(1.05,b['eta_cstar']+.12))
    ax.legend(fontsize=8)
    ax=axes[1,0];ax.plot(t,d['cstar_theory_m_s'],color=BLUE,label='Theoretical c* (input / supplied table)')
    ax.plot(t,d['cstar_effective_m_s'],color=GREEN,label='Effective c* = eta x theoretical c*')
    ax.set(xlabel='Time [s]',ylabel='Characteristic velocity [m/s]',title='Theoretical and effective c*');ax.legend(fontsize=7)
    ax=axes[1,1]
    if empirical:
        a=np.array(result['eta_curve']);ax.plot(a[:,0],a[:,1],'o--',color=AMBER,label='Supplied L* / eta points')
    points=ax.scatter(d['Lstar_m'],d['eta_cstar'],c=t,cmap='viridis',s=9,label='Burn trajectory (model)')
    fig.colorbar(points,ax=ax,label='Time [s]',shrink=.8)
    ax.set(xlabel='L* [m]',ylabel='c* efficiency [-]',title='L* versus efficiency | '+('calibration applied' if empirical else 'no empirical law inferred'))
    if not empirical:ax.set_ylim(max(0,b['eta_cstar']-.12),min(1.05,b['eta_cstar']+.12))
    ax.legend(fontsize=7)
    for ax in axes.flat: ax.grid(alpha=.22);ax.spines[['top','right']].set_visible(False)
    fig.suptitle('L* and c* efficiency | '+tag+' | not an independently predicted efficiency',fontsize=11,weight='bold')
    fig.subplots_adjust(left=.10,right=.97,bottom=.10,top=.87,wspace=.42,hspace=.5)


def efficiency_3d(fig,result):
    fig.clear();ax=fig.add_subplot(111,projection='3d');d=result['data']
    ax.plot(d['time_s'],d['Lstar_m'],d['eta_cstar'],color=BLUE,alpha=.7)
    s=ax.scatter(d['time_s'],d['Lstar_m'],d['eta_cstar'],c=d['oxidizer_flow_kg_s'],cmap='viridis',s=12)
    ax.set(xlabel='Time [s]',ylabel='L* [m]',zlabel='c* efficiency [-]')
    ax.set_title('Time / L* / efficiency trajectory\nEfficiency comes from an input assumption or supplied calibration',fontsize=11,pad=20)
    ax.view_init(elev=25,azim=-125)
    fig.colorbar(s,ax=ax,shrink=.6,pad=.10,label='Oxidizer mass flow [kg/s]')
    fig.subplots_adjust(left=.04,right=.90,bottom=.06,top=.86)


VIEWS={'burn_history':history_plot,'Lstar_eta':efficiency_plot,'Lstar_eta_3d':efficiency_3d}


def make_burn_figures(result):
    figures={}
    for name,draw in VIEWS.items():
        fig=Figure(figsize=(12,9 if name=='burn_history' else 7.5),dpi=110)
        draw(fig,result);figures[name]=fig
    return figures


def export_burn_all(directory,result,figures=None):
    from subaru_transient_core import export_burn
    out=export_burn(directory,result)
    for name,fig in (figures or make_burn_figures(result)).items():fig.savefig(out/(name+'.png'),dpi=160,facecolor='white')
    return out
