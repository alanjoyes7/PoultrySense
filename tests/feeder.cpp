// Native test for the same state machine used by the ESP32.
#include "../firmware/src/intake.h"
#include <assert.h>
int main() {
  VisitScale::Meal result = {};
  for (int scenario=0; scenario<11; ++scenario) {
    VisitScale meter;
    unsigned records = 0;
    for (unsigned t=0; t<17000; t+=100) {
      bool occupied = (t>=2000 && t<5000) || (scenario==4 && t==5700);
      bool sample = !occupied && !(scenario==5 && t>=1200 && t<2000);
      float grams = t<2000 ? 250 : scenario==6 ? 252 : scenario==7 ? 249.5f :
        scenario==8 ? 10 : scenario==9 ? (t%200 ? 230 : 235) : 238;
      const char *tag = scenario==1 || (scenario==2 && t>2600) ? "" :
        scenario==3 && t>2600 ? "BACA" : "AF10";
      if (meter.poll(t,occupied,tag,scenario==10 && t==3200,sample,grams,result)) {
        ++records;
        assert(!strcmp(result.tag,"AF10"));
        assert(result.before==250 && result.after==238);
      }
    }
    assert(records == (scenario==0 ? 1u : 0u));
  }
}
