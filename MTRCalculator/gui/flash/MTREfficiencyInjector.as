package
{
   import net.wg.data.constants.generated.LAYER_NAMES;
   import net.wg.gui.components.containers.MainViewContainer;
   import net.wg.infrastructure.base.AbstractView;
   import net.wg.infrastructure.interfaces.ISimpleManagedContainer;
   
   public class MTREfficiencyInjector extends AbstractView
   {
	   
      public var componentUI:Class = null;
      public var componentName:String = null;
      
      public function MTREfficiencyInjector()
      {
         super();
      }
      
	  // onPopulate() вызывается для заполнения представления данными, когда все готово для начала работы
      override protected function onPopulate() : void
      {
         componentName = "MTREfficiencyUI";
         componentUI = MTREfficiencyUI;
		  
         var mainViewContainer:MainViewContainer;
         var idx:int = 0;
         var view:AbstractView = null;
         var component = null;
		  
         super.onPopulate();
		  
         mainViewContainer = MainViewContainer(App.containerMgr.getContainer(LAYER_NAMES.LAYER_ORDER.indexOf(LAYER_NAMES.VIEWS)));
         while(idx < mainViewContainer.numChildren)
         {
            view = mainViewContainer.getChildAt(idx) as AbstractView;
            if(view)
            {
               component = new componentUI();
               component.componentName = componentName;
               component.mainViewPage = view;
               component.initView();
               break;
            }
            idx++;
			// Устанавливаем фокус (чтобы чат был готов к вводу)
			mainViewContainer.setFocusedView(mainViewContainer.getTopmostView());
         }
      }
   }
}