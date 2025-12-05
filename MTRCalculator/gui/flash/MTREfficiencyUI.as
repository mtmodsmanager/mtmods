package  {
		
	import flash.events.MouseEvent;
	import flash.geom.Point;
	import flash.text.TextField;
	
	import net.wg.infrastructure.base.BaseDAAPIComponent;
	import net.wg.infrastructure.base.AbstractView;
	
	
	public class MTREfficiencyUI extends BaseDAAPIComponent {
		
		public var vehicle_mtr:TextField;
		public var delta_vehicle_mtr:TextField;
		public var vehicle_indicator:Indicator;
		public var account_mtr:TextField;
		public var delta_account_mtr:TextField;
		public var account_indicator:Indicator;
		
		public var mainViewPage:AbstractView;
        public var componentName:String;
		public var offsetPosition:Array = [0, 0]
		
		public var savePositionS:Function;
		
		
		public function MTREfficiencyUI() {
			super();
			// Прикрепляем слушатели
			this.addEventListener(MouseEvent.MOUSE_DOWN, startDragObject);
			this.addEventListener(MouseEvent.MOUSE_UP, stopDragObject);
		}
		
		public function initView():void {
			//trace("MTREfficiencyUI.initView() is called!");
			if(!mainViewPage.contains(this))
			{
				mainViewPage.addChild(this);
			}
			if(!mainViewPage.isFlashComponentRegisteredS(componentName))
			{
				mainViewPage.registerFlashComponentS(this,componentName);
			}
		}
		
		override protected function onPopulate(): void {
			//trace("MTREfficiencyUI.onPopulate is called!");
			super.onPopulate();
		}
		
		public function as_setSettings(data: Object):void {
			//trace("MTREfficiencyUI.as_setSettings() вызван");
			setPosition(data.offset);
		}
		
		public function as_setData(data:Object):void {
			//trace("MTREfficiencyUI.as_setData() вызван")
			if (data.state){
				as_setState(data.state);
				return
			}
	
			vehicle_mtr.text = formatNumber(data.vehicle_mtr);
			var deltaVehMTRText:String = data.delta_vehicle_mtr.toString();
			if (data.delta_vehicle_mtr > 0) {
				deltaVehMTRText = '+' + deltaVehMTRText
			} 
			delta_vehicle_mtr.text = deltaVehMTRText;
			vehicle_indicator.setState(data.vehicle_indicator);

			account_mtr.text = '~' + formatNumber(data.account_mtr);
			var deltaAccMTRText:String = data.delta_account_mtr.toString();
			if (data.delta_account_mtr > 0) {
				deltaAccMTRText = '+' + deltaAccMTRText
			} 
			delta_account_mtr.text = deltaAccMTRText;
			account_indicator.setState(data.account_indicator);
		}
		
		function formatNumber(value:Number):String {
			var str:String = int(value).toString();
			if (str.length > 3) {
				return str.substr(0, str.length - 3) + " " + str.substr(-3);
			}
			return str;
		}

		public function as_setVisible(isVisible:Boolean) : void {
			//trace("MTREfficiencyUI.as_setVisible is called!");
			visible = isVisible;
		}
		
		public function as_setState(state:String):void {
			//trace("as_setState was called");
			this.gotoAndStop(state);
		}
		
		protected function startDragObject(e:MouseEvent):void {
			this.startDrag();
		}

		protected function stopDragObject(e:MouseEvent):void {
			this.stopDrag();
			var screenCenter = getScreenSize();
			offsetPosition = [this.x - screenCenter.x, this.y - screenCenter.y];
			//trace("stopDragObject is called", offsetPosition);
			savePositionS(this.offsetPosition);
			//// Сохраняем положение в конфиге
			//savePosition(offsetPosition);
		}
		
		public function setPosition(offset:Array):void {
			var screenCenter = getScreenSize();
			offsetPosition = offset;
			x = screenCenter.x + offsetPosition[0];
			y = screenCenter.y + offsetPosition[1];
		}
		
		public function getScreenSize():Point {
			//trace("Определяем стартовые координата середина экрана");
			var xPosition: int = int(App.appWidth / 2);
			var yPosition: int = int(App.appHeight / 2);
			return new Point(xPosition, yPosition);
		}
	}
	
}