"""Scrollable input forms; wheel bindings apply only inside their own panel."""
import tkinter as tk
from tkinter import ttk


class ScrollForm(ttk.Frame):
    def __init__(self,parent,padding=12):
        super().__init__(parent)
        self.columnconfigure(0,weight=1)
        self.rowconfigure(0,weight=1)
        background=ttk.Style(self).lookup('TFrame','background') or '#f0f0f0'
        self.canvas=tk.Canvas(self,width=340,height=1,highlightthickness=0,
                              background=background,yscrollincrement=24)
        self.scrollbar=ttk.Scrollbar(self,orient='vertical',command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=0,column=0,sticky='nsew')
        self.scrollbar.grid(row=0,column=1,sticky='ns')
        self.content=ttk.Frame(self.canvas,padding=padding)
        self._window=self.canvas.create_window(0,0,window=self.content,anchor='nw')
        self.canvas.bind('<Configure>',self._resize,add='+')
        self.content.bind('<Configure>',self._content_changed,add='+')
        self._tag='SubaruScrollForm'+str(id(self))
        self.bind_class(self._tag,'<MouseWheel>',self._wheel)
        self.bind_class(self._tag,'<Button-4>',self._wheel)
        self.bind_class(self._tag,'<Button-5>',self._wheel)
        self.bind_class(self._tag,'<FocusIn>',self._reveal_focus)
        self.content.bind('<Map>',lambda _:self._tag_children(),add='+')
        self.after_idle(self._tag_children)

    def _resize(self,event):
        self.canvas.itemconfigure(self._window,width=max(1,event.width))
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))

    def _content_changed(self,_=None):
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))
        self._tag_children()

    def _tag_children(self):
        def tag(widget):
            tags=widget.bindtags()
            if self._tag not in tags:
                # Run before widget class bindings, so a combobox wheel scrolls
                # the panel instead of accidentally changing its selection.
                widget.bindtags((self._tag,)+tags)
            for child in widget.winfo_children():tag(child)
        if self.winfo_exists():tag(self)

    def _wheel(self,event):
        button=getattr(event,'num',None)
        if button==4:units=-3
        elif button==5:units=3
        else:
            delta=getattr(event,'delta',0)
            if not delta:return None
            if self.tk.call('tk','windowingsystem')=='aqua':
                units=-int(delta)
            else:
                units=-int(delta/120)*3
                if units==0:units=-1 if delta>0 else 1
        self.canvas.yview_scroll(units,'units')
        return 'break'

    def _reveal_focus(self,event):
        widget=event.widget
        ancestor=widget
        while ancestor is not self.content:
            ancestor=getattr(ancestor,'master',None)
            if ancestor is None:return
        if not widget.winfo_ismapped():return
        top=self.canvas.canvasy(0)
        height=self.canvas.winfo_height()
        y=widget.winfo_rooty()-self.content.winfo_rooty()
        bottom=y+widget.winfo_height()
        total=max(self.content.winfo_height(),1)
        if y<top+4:self.canvas.yview_moveto(max(0,y-8)/total)
        elif bottom>top+height-4:self.canvas.yview_moveto(max(0,bottom-height+8)/total)
