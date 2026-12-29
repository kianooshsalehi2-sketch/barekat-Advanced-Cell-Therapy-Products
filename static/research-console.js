"use strict";
    const API="/api/v1";
    const SAFE_ID=/^[A-Za-z0-9_-]{1,64}$/;
    const ANTIGENS=["CD19","CD20","BCMA","HER2","EGFR","PD-L1","MUC1","CEA"];
    const out=document.getElementById("out");

    function show(value){
      if(out) out.textContent=typeof value==="string"?value:JSON.stringify(value,null,2);
    }
    function validId(value){return SAFE_ID.test(value)}
    function setVisible(id,visible){document.getElementById(id).hidden=!visible}
    async function requestJson(path,options={}){
      const fetchOptions=options;
      const headers={"Content-Type":"application/json","Accept":"application/json",...(fetchOptions.headers||{})};
      const response=await fetch(API+path,{
        ...fetchOptions,
        headers,
        cache:"no-store",
        credentials:"same-origin"
      });
      const raw=await response.text();
      let payload;
      try{payload=raw?JSON.parse(raw):null}catch{payload={detail:"پاسخ سرور JSON معتبر نبود."}}
      if(!response.ok){
        const detail=typeof payload?.detail==="string"?payload.detail:"درخواست انجام نشد.";
        throw new Error("HTTP "+response.status+" — "+detail);
      }
      return payload;
    }

    async function withBusy(button,operation){
      button.disabled=true;
      const previous=button.textContent;
      button.textContent="در حال اجرا…";
      try{await operation()}catch(error){
        const message="خطا: "+(error instanceof Error?error.message:"خطای نامشخص");
        show(message);
      }
      finally{button.disabled=false;button.textContent=previous}
    }

    async function loadGovernance(){
      try{
        const data=await requestJson("/ml/governance",{method:"GET"});
        document.getElementById("governanceNotice").textContent=data.notice||"فقط پژوهشی: اعتبار بالینی اثبات نشده است.";
      }catch{
        document.getElementById("governanceNotice").textContent="فقط پژوهشی: وضعیت حاکمیت مدل از سرور دریافت نشد؛ خروجی برای تصمیم درمانی استفاده نشود.";
      }
    }

    async function loadEnvironmentSummary(){
      const apiStatus=document.getElementById("apiStatus");
      const registryStatus=document.getElementById("registryStatus");
      try{
        const health=await requestJson("/health/ready",{method:"GET"});
        apiStatus.textContent="API: "+(health.status||"نامشخص")+" | پایگاه داده: "+(health.services?.database||"نامشخص")+" | مدل: "+(health.services?.response_model||"نامشخص");
      }catch(error){apiStatus.textContent="وضعیت API در دسترس نیست: "+error.message}
      try{
        const registry=await requestJson("/ml/registry",{method:"GET"});
        registryStatus.textContent="نسخه تولیدی: "+(registry.production_version||"هیچ نسخه‌ای ثبت نشده است")+" | نسخه‌های پژوهشی: "+(registry.versions||[]).map(v=>v.version||v.name||"نسخه").join(", ");
      }catch(error){registryStatus.textContent="وضعیت ثبت مدل دریافت نشد: "+error.message}
    }

    document.getElementById("refreshStatusButton").addEventListener("click",()=>{
      withBusy(document.getElementById("refreshStatusButton"),loadEnvironmentSummary);
    });

    document.getElementById("registerForm").addEventListener("submit",event=>{
      event.preventDefault();
      const button=document.getElementById("registerButton");
      const patient_id=document.getElementById("patientId").value.trim();
      if(!validId(patient_id)){show("شناسه نامعتبر است؛ فقط حروف انگلیسی، عدد، _ و - و حداکثر ۶۴ کاراکتر.");return}

      let antigen_expression;
      let hlaValues;
      try{
        antigen_expression=ANTIGENS.map(antigen=>{
          const field=document.querySelector('[data-antigen="'+antigen+'"]');
          const value=Number(field.value);
          if(field.value.trim()===""||!Number.isFinite(value)||value<0||value>100) throw new Error("برای هر هشت آنتی‌ژن باید مقدار اندازه‌گیری‌شده بین صفر تا صد وارد شود.");
          return {antigen,expression_pct:value};
        });
        const hlaA=document.getElementById("hla_a");
        const hlaDrb=document.getElementById("hla_drb");
        hlaValues=[hlaA,hlaDrb].map(field=>{
          const value=Number(field.value);
          if(field.value.trim()===""||!Number.isInteger(value)||value<0||value>2) throw new Error("هر دو مقدار HLA باید عدد صحیح بین صفر و دو باشند.");
          return value;
        });
      }catch(error){show(error instanceof Error?error.message:"ورودی پروفایل نامعتبر است.");return}
      const payload={
        patient_id,
        hla_profile:[
          {allele:"HLA-A*02:01",copies:hlaValues[0]},
          {allele:"HLA-DRB1*01:01",copies:hlaValues[1]}
        ],
        antigen_expression
      };
      withBusy(button,async()=>{
        const result=await requestJson("/patients/",{method:"POST",body:JSON.stringify(payload)});
        show(result);
        document.getElementById("planPatient").value=patient_id;
      });
    });

    document.getElementById("planForm").addEventListener("submit",event=>{
      event.preventDefault();
      const button=document.getElementById("planButton");
      const patient_id=document.getElementById("planPatient").value.trim();
      const target_antigen=document.getElementById("targetAntigen").value;
      const car_version=document.getElementById("carVersion").value;
      const dose_cells=Number(document.getElementById("doseCells").value);
      if(!validId(patient_id)){show("شناسه نامعتبر است؛ فقط حروف انگلیسی، عدد، _ و - و حداکثر ۶۴ کاراکتر.");return}
      if(!Number.isInteger(dose_cells)||dose_cells<=0||dose_cells>1e12){show("پارامتر شبیه‌سازی باید عددی مثبت و در محدوده مجاز باشد.");return}
      withBusy(button,async()=>{
        const data=await requestJson("/therapy/plan",{method:"POST",body:JSON.stringify({patient_id,target_antigen,car_version,dose_cells})});
        show(data);
      });
    });

    loadGovernance();
    loadEnvironmentSummary();
    show("داشبورد پژوهشی آماده است. قبل از اجرای سناریو، وضعیت API و مدل را بررسی کنید.");
