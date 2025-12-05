package  {
	
	import flash.display.MovieClip;
	
	
	public class Indicator extends MovieClip {
		
		
		public function Indicator() {
			// constructor code
		}
		
		public function setState(state:String):void {
			if (state){
				this.visible = true;
				this.gotoAndStop(state);
			}
			else {
				this.visible = false;
			}
		}
	}
	
}
