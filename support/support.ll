; ModuleID = '/var/folders/2j/sb9lktsj6x9cwdqxzdtd4kl80000gn/T/tmpfyc15wx2.cpp'
source_filename = "/var/folders/2j/sb9lktsj6x9cwdqxzdtd4kl80000gn/T/tmpfyc15wx2.cpp"
target datalayout = "e-m:o-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx26.0.0"

@.str = private unnamed_addr constant [3 x i8] c"%g\00", align 1
@.str.1 = private unnamed_addr constant [5 x i8] c"True\00", align 1
@.str.2 = private unnamed_addr constant [6 x i8] c"False\00", align 1
@llvm.used = appending global [605 x ptr] [ptr @_add_bool_bool, ptr @_add_bool_float32, ptr @_add_bool_float64, ptr @_add_bool_int16, ptr @_add_bool_int32, ptr @_add_bool_int64, ptr @_add_bool_int8, ptr @_add_bool_uint16, ptr @_add_bool_uint32, ptr @_add_bool_uint64, ptr @_add_bool_uint8, ptr @_add_float32_bool, ptr @_add_float32_float32, ptr @_add_float32_float64, ptr @_add_float32_int16, ptr @_add_float32_int32, ptr @_add_float32_int64, ptr @_add_float32_int8, ptr @_add_float32_uint16, ptr @_add_float32_uint32, ptr @_add_float32_uint64, ptr @_add_float32_uint8, ptr @_add_float64_bool, ptr @_add_float64_float32, ptr @_add_float64_float64, ptr @_add_float64_int16, ptr @_add_float64_int32, ptr @_add_float64_int64, ptr @_add_float64_int8, ptr @_add_float64_uint16, ptr @_add_float64_uint32, ptr @_add_float64_uint64, ptr @_add_float64_uint8, ptr @_add_int16_bool, ptr @_add_int16_float32, ptr @_add_int16_float64, ptr @_add_int16_int16, ptr @_add_int16_int32, ptr @_add_int16_int64, ptr @_add_int16_int8, ptr @_add_int16_uint16, ptr @_add_int16_uint32, ptr @_add_int16_uint64, ptr @_add_int16_uint8, ptr @_add_int32_bool, ptr @_add_int32_float32, ptr @_add_int32_float64, ptr @_add_int32_int16, ptr @_add_int32_int32, ptr @_add_int32_int64, ptr @_add_int32_int8, ptr @_add_int32_uint16, ptr @_add_int32_uint32, ptr @_add_int32_uint64, ptr @_add_int32_uint8, ptr @_add_int64_bool, ptr @_add_int64_float32, ptr @_add_int64_float64, ptr @_add_int64_int16, ptr @_add_int64_int32, ptr @_add_int64_int64, ptr @_add_int64_int8, ptr @_add_int64_uint16, ptr @_add_int64_uint32, ptr @_add_int64_uint64, ptr @_add_int64_uint8, ptr @_add_int8_bool, ptr @_add_int8_float32, ptr @_add_int8_float64, ptr @_add_int8_int16, ptr @_add_int8_int32, ptr @_add_int8_int64, ptr @_add_int8_int8, ptr @_add_int8_uint16, ptr @_add_int8_uint32, ptr @_add_int8_uint64, ptr @_add_int8_uint8, ptr @_add_uint16_bool, ptr @_add_uint16_float32, ptr @_add_uint16_float64, ptr @_add_uint16_int16, ptr @_add_uint16_int32, ptr @_add_uint16_int64, ptr @_add_uint16_int8, ptr @_add_uint16_uint16, ptr @_add_uint16_uint32, ptr @_add_uint16_uint64, ptr @_add_uint16_uint8, ptr @_add_uint32_bool, ptr @_add_uint32_float32, ptr @_add_uint32_float64, ptr @_add_uint32_int16, ptr @_add_uint32_int32, ptr @_add_uint32_int64, ptr @_add_uint32_int8, ptr @_add_uint32_uint16, ptr @_add_uint32_uint32, ptr @_add_uint32_uint64, ptr @_add_uint32_uint8, ptr @_add_uint64_bool, ptr @_add_uint64_float32, ptr @_add_uint64_float64, ptr @_add_uint64_int16, ptr @_add_uint64_int32, ptr @_add_uint64_int64, ptr @_add_uint64_int8, ptr @_add_uint64_uint16, ptr @_add_uint64_uint32, ptr @_add_uint64_uint64, ptr @_add_uint64_uint8, ptr @_add_uint8_bool, ptr @_add_uint8_float32, ptr @_add_uint8_float64, ptr @_add_uint8_int16, ptr @_add_uint8_int32, ptr @_add_uint8_int64, ptr @_add_uint8_int8, ptr @_add_uint8_uint16, ptr @_add_uint8_uint32, ptr @_add_uint8_uint64, ptr @_add_uint8_uint8, ptr @_div_bool_bool, ptr @_div_bool_float32, ptr @_div_bool_float64, ptr @_div_bool_int16, ptr @_div_bool_int32, ptr @_div_bool_int64, ptr @_div_bool_int8, ptr @_div_bool_uint16, ptr @_div_bool_uint32, ptr @_div_bool_uint64, ptr @_div_bool_uint8, ptr @_div_float32_bool, ptr @_div_float32_float32, ptr @_div_float32_float64, ptr @_div_float32_int16, ptr @_div_float32_int32, ptr @_div_float32_int64, ptr @_div_float32_int8, ptr @_div_float32_uint16, ptr @_div_float32_uint32, ptr @_div_float32_uint64, ptr @_div_float32_uint8, ptr @_div_float64_bool, ptr @_div_float64_float32, ptr @_div_float64_float64, ptr @_div_float64_int16, ptr @_div_float64_int32, ptr @_div_float64_int64, ptr @_div_float64_int8, ptr @_div_float64_uint16, ptr @_div_float64_uint32, ptr @_div_float64_uint64, ptr @_div_float64_uint8, ptr @_div_int16_bool, ptr @_div_int16_float32, ptr @_div_int16_float64, ptr @_div_int16_int16, ptr @_div_int16_int32, ptr @_div_int16_int64, ptr @_div_int16_int8, ptr @_div_int16_uint16, ptr @_div_int16_uint32, ptr @_div_int16_uint64, ptr @_div_int16_uint8, ptr @_div_int32_bool, ptr @_div_int32_float32, ptr @_div_int32_float64, ptr @_div_int32_int16, ptr @_div_int32_int32, ptr @_div_int32_int64, ptr @_div_int32_int8, ptr @_div_int32_uint16, ptr @_div_int32_uint32, ptr @_div_int32_uint64, ptr @_div_int32_uint8, ptr @_div_int64_bool, ptr @_div_int64_float32, ptr @_div_int64_float64, ptr @_div_int64_int16, ptr @_div_int64_int32, ptr @_div_int64_int64, ptr @_div_int64_int8, ptr @_div_int64_uint16, ptr @_div_int64_uint32, ptr @_div_int64_uint64, ptr @_div_int64_uint8, ptr @_div_int8_bool, ptr @_div_int8_float32, ptr @_div_int8_float64, ptr @_div_int8_int16, ptr @_div_int8_int32, ptr @_div_int8_int64, ptr @_div_int8_int8, ptr @_div_int8_uint16, ptr @_div_int8_uint32, ptr @_div_int8_uint64, ptr @_div_int8_uint8, ptr @_div_uint16_bool, ptr @_div_uint16_float32, ptr @_div_uint16_float64, ptr @_div_uint16_int16, ptr @_div_uint16_int32, ptr @_div_uint16_int64, ptr @_div_uint16_int8, ptr @_div_uint16_uint16, ptr @_div_uint16_uint32, ptr @_div_uint16_uint64, ptr @_div_uint16_uint8, ptr @_div_uint32_bool, ptr @_div_uint32_float32, ptr @_div_uint32_float64, ptr @_div_uint32_int16, ptr @_div_uint32_int32, ptr @_div_uint32_int64, ptr @_div_uint32_int8, ptr @_div_uint32_uint16, ptr @_div_uint32_uint32, ptr @_div_uint32_uint64, ptr @_div_uint32_uint8, ptr @_div_uint64_bool, ptr @_div_uint64_float32, ptr @_div_uint64_float64, ptr @_div_uint64_int16, ptr @_div_uint64_int32, ptr @_div_uint64_int64, ptr @_div_uint64_int8, ptr @_div_uint64_uint16, ptr @_div_uint64_uint32, ptr @_div_uint64_uint64, ptr @_div_uint64_uint8, ptr @_div_uint8_bool, ptr @_div_uint8_float32, ptr @_div_uint8_float64, ptr @_div_uint8_int16, ptr @_div_uint8_int32, ptr @_div_uint8_int64, ptr @_div_uint8_int8, ptr @_div_uint8_uint16, ptr @_div_uint8_uint32, ptr @_div_uint8_uint64, ptr @_div_uint8_uint8, ptr @_mul_bool_bool, ptr @_mul_bool_float32, ptr @_mul_bool_float64, ptr @_mul_bool_int16, ptr @_mul_bool_int32, ptr @_mul_bool_int64, ptr @_mul_bool_int8, ptr @_mul_bool_uint16, ptr @_mul_bool_uint32, ptr @_mul_bool_uint64, ptr @_mul_bool_uint8, ptr @_mul_float32_bool, ptr @_mul_float32_float32, ptr @_mul_float32_float64, ptr @_mul_float32_int16, ptr @_mul_float32_int32, ptr @_mul_float32_int64, ptr @_mul_float32_int8, ptr @_mul_float32_uint16, ptr @_mul_float32_uint32, ptr @_mul_float32_uint64, ptr @_mul_float32_uint8, ptr @_mul_float64_bool, ptr @_mul_float64_float32, ptr @_mul_float64_float64, ptr @_mul_float64_int16, ptr @_mul_float64_int32, ptr @_mul_float64_int64, ptr @_mul_float64_int8, ptr @_mul_float64_uint16, ptr @_mul_float64_uint32, ptr @_mul_float64_uint64, ptr @_mul_float64_uint8, ptr @_mul_int16_bool, ptr @_mul_int16_float32, ptr @_mul_int16_float64, ptr @_mul_int16_int16, ptr @_mul_int16_int32, ptr @_mul_int16_int64, ptr @_mul_int16_int8, ptr @_mul_int16_uint16, ptr @_mul_int16_uint32, ptr @_mul_int16_uint64, ptr @_mul_int16_uint8, ptr @_mul_int32_bool, ptr @_mul_int32_float32, ptr @_mul_int32_float64, ptr @_mul_int32_int16, ptr @_mul_int32_int32, ptr @_mul_int32_int64, ptr @_mul_int32_int8, ptr @_mul_int32_uint16, ptr @_mul_int32_uint32, ptr @_mul_int32_uint64, ptr @_mul_int32_uint8, ptr @_mul_int64_bool, ptr @_mul_int64_float32, ptr @_mul_int64_float64, ptr @_mul_int64_int16, ptr @_mul_int64_int32, ptr @_mul_int64_int64, ptr @_mul_int64_int8, ptr @_mul_int64_uint16, ptr @_mul_int64_uint32, ptr @_mul_int64_uint64, ptr @_mul_int64_uint8, ptr @_mul_int8_bool, ptr @_mul_int8_float32, ptr @_mul_int8_float64, ptr @_mul_int8_int16, ptr @_mul_int8_int32, ptr @_mul_int8_int64, ptr @_mul_int8_int8, ptr @_mul_int8_uint16, ptr @_mul_int8_uint32, ptr @_mul_int8_uint64, ptr @_mul_int8_uint8, ptr @_mul_uint16_bool, ptr @_mul_uint16_float32, ptr @_mul_uint16_float64, ptr @_mul_uint16_int16, ptr @_mul_uint16_int32, ptr @_mul_uint16_int64, ptr @_mul_uint16_int8, ptr @_mul_uint16_uint16, ptr @_mul_uint16_uint32, ptr @_mul_uint16_uint64, ptr @_mul_uint16_uint8, ptr @_mul_uint32_bool, ptr @_mul_uint32_float32, ptr @_mul_uint32_float64, ptr @_mul_uint32_int16, ptr @_mul_uint32_int32, ptr @_mul_uint32_int64, ptr @_mul_uint32_int8, ptr @_mul_uint32_uint16, ptr @_mul_uint32_uint32, ptr @_mul_uint32_uint64, ptr @_mul_uint32_uint8, ptr @_mul_uint64_bool, ptr @_mul_uint64_float32, ptr @_mul_uint64_float64, ptr @_mul_uint64_int16, ptr @_mul_uint64_int32, ptr @_mul_uint64_int64, ptr @_mul_uint64_int8, ptr @_mul_uint64_uint16, ptr @_mul_uint64_uint32, ptr @_mul_uint64_uint64, ptr @_mul_uint64_uint8, ptr @_mul_uint8_bool, ptr @_mul_uint8_float32, ptr @_mul_uint8_float64, ptr @_mul_uint8_int16, ptr @_mul_uint8_int32, ptr @_mul_uint8_int64, ptr @_mul_uint8_int8, ptr @_mul_uint8_uint16, ptr @_mul_uint8_uint32, ptr @_mul_uint8_uint64, ptr @_mul_uint8_uint8, ptr @_sub_bool_bool, ptr @_sub_bool_float32, ptr @_sub_bool_float64, ptr @_sub_bool_int16, ptr @_sub_bool_int32, ptr @_sub_bool_int64, ptr @_sub_bool_int8, ptr @_sub_bool_uint16, ptr @_sub_bool_uint32, ptr @_sub_bool_uint64, ptr @_sub_bool_uint8, ptr @_sub_float32_bool, ptr @_sub_float32_float32, ptr @_sub_float32_float64, ptr @_sub_float32_int16, ptr @_sub_float32_int32, ptr @_sub_float32_int64, ptr @_sub_float32_int8, ptr @_sub_float32_uint16, ptr @_sub_float32_uint32, ptr @_sub_float32_uint64, ptr @_sub_float32_uint8, ptr @_sub_float64_bool, ptr @_sub_float64_float32, ptr @_sub_float64_float64, ptr @_sub_float64_int16, ptr @_sub_float64_int32, ptr @_sub_float64_int64, ptr @_sub_float64_int8, ptr @_sub_float64_uint16, ptr @_sub_float64_uint32, ptr @_sub_float64_uint64, ptr @_sub_float64_uint8, ptr @_sub_int16_bool, ptr @_sub_int16_float32, ptr @_sub_int16_float64, ptr @_sub_int16_int16, ptr @_sub_int16_int32, ptr @_sub_int16_int64, ptr @_sub_int16_int8, ptr @_sub_int16_uint16, ptr @_sub_int16_uint32, ptr @_sub_int16_uint64, ptr @_sub_int16_uint8, ptr @_sub_int32_bool, ptr @_sub_int32_float32, ptr @_sub_int32_float64, ptr @_sub_int32_int16, ptr @_sub_int32_int32, ptr @_sub_int32_int64, ptr @_sub_int32_int8, ptr @_sub_int32_uint16, ptr @_sub_int32_uint32, ptr @_sub_int32_uint64, ptr @_sub_int32_uint8, ptr @_sub_int64_bool, ptr @_sub_int64_float32, ptr @_sub_int64_float64, ptr @_sub_int64_int16, ptr @_sub_int64_int32, ptr @_sub_int64_int64, ptr @_sub_int64_int8, ptr @_sub_int64_uint16, ptr @_sub_int64_uint32, ptr @_sub_int64_uint64, ptr @_sub_int64_uint8, ptr @_sub_int8_bool, ptr @_sub_int8_float32, ptr @_sub_int8_float64, ptr @_sub_int8_int16, ptr @_sub_int8_int32, ptr @_sub_int8_int64, ptr @_sub_int8_int8, ptr @_sub_int8_uint16, ptr @_sub_int8_uint32, ptr @_sub_int8_uint64, ptr @_sub_int8_uint8, ptr @_sub_uint16_bool, ptr @_sub_uint16_float32, ptr @_sub_uint16_float64, ptr @_sub_uint16_int16, ptr @_sub_uint16_int32, ptr @_sub_uint16_int64, ptr @_sub_uint16_int8, ptr @_sub_uint16_uint16, ptr @_sub_uint16_uint32, ptr @_sub_uint16_uint64, ptr @_sub_uint16_uint8, ptr @_sub_uint32_bool, ptr @_sub_uint32_float32, ptr @_sub_uint32_float64, ptr @_sub_uint32_int16, ptr @_sub_uint32_int32, ptr @_sub_uint32_int64, ptr @_sub_uint32_int8, ptr @_sub_uint32_uint16, ptr @_sub_uint32_uint32, ptr @_sub_uint32_uint64, ptr @_sub_uint32_uint8, ptr @_sub_uint64_bool, ptr @_sub_uint64_float32, ptr @_sub_uint64_float64, ptr @_sub_uint64_int16, ptr @_sub_uint64_int32, ptr @_sub_uint64_int64, ptr @_sub_uint64_int8, ptr @_sub_uint64_uint16, ptr @_sub_uint64_uint32, ptr @_sub_uint64_uint64, ptr @_sub_uint64_uint8, ptr @_sub_uint8_bool, ptr @_sub_uint8_float32, ptr @_sub_uint8_float64, ptr @_sub_uint8_int16, ptr @_sub_uint8_int32, ptr @_sub_uint8_int64, ptr @_sub_uint8_int8, ptr @_sub_uint8_uint16, ptr @_sub_uint8_uint32, ptr @_sub_uint8_uint64, ptr @_sub_uint8_uint8, ptr @_truncdiv_bool_bool, ptr @_truncdiv_bool_float32, ptr @_truncdiv_bool_float64, ptr @_truncdiv_bool_int16, ptr @_truncdiv_bool_int32, ptr @_truncdiv_bool_int64, ptr @_truncdiv_bool_int8, ptr @_truncdiv_bool_uint16, ptr @_truncdiv_bool_uint32, ptr @_truncdiv_bool_uint64, ptr @_truncdiv_bool_uint8, ptr @_truncdiv_float32_bool, ptr @_truncdiv_float32_float32, ptr @_truncdiv_float32_float64, ptr @_truncdiv_float32_int16, ptr @_truncdiv_float32_int32, ptr @_truncdiv_float32_int64, ptr @_truncdiv_float32_int8, ptr @_truncdiv_float32_uint16, ptr @_truncdiv_float32_uint32, ptr @_truncdiv_float32_uint64, ptr @_truncdiv_float32_uint8, ptr @_truncdiv_float64_bool, ptr @_truncdiv_float64_float32, ptr @_truncdiv_float64_float64, ptr @_truncdiv_float64_int16, ptr @_truncdiv_float64_int32, ptr @_truncdiv_float64_int64, ptr @_truncdiv_float64_int8, ptr @_truncdiv_float64_uint16, ptr @_truncdiv_float64_uint32, ptr @_truncdiv_float64_uint64, ptr @_truncdiv_float64_uint8, ptr @_truncdiv_int16_bool, ptr @_truncdiv_int16_float32, ptr @_truncdiv_int16_float64, ptr @_truncdiv_int16_int16, ptr @_truncdiv_int16_int32, ptr @_truncdiv_int16_int64, ptr @_truncdiv_int16_int8, ptr @_truncdiv_int16_uint16, ptr @_truncdiv_int16_uint32, ptr @_truncdiv_int16_uint64, ptr @_truncdiv_int16_uint8, ptr @_truncdiv_int32_bool, ptr @_truncdiv_int32_float32, ptr @_truncdiv_int32_float64, ptr @_truncdiv_int32_int16, ptr @_truncdiv_int32_int32, ptr @_truncdiv_int32_int64, ptr @_truncdiv_int32_int8, ptr @_truncdiv_int32_uint16, ptr @_truncdiv_int32_uint32, ptr @_truncdiv_int32_uint64, ptr @_truncdiv_int32_uint8, ptr @_truncdiv_int64_bool, ptr @_truncdiv_int64_float32, ptr @_truncdiv_int64_float64, ptr @_truncdiv_int64_int16, ptr @_truncdiv_int64_int32, ptr @_truncdiv_int64_int64, ptr @_truncdiv_int64_int8, ptr @_truncdiv_int64_uint16, ptr @_truncdiv_int64_uint32, ptr @_truncdiv_int64_uint64, ptr @_truncdiv_int64_uint8, ptr @_truncdiv_int8_bool, ptr @_truncdiv_int8_float32, ptr @_truncdiv_int8_float64, ptr @_truncdiv_int8_int16, ptr @_truncdiv_int8_int32, ptr @_truncdiv_int8_int64, ptr @_truncdiv_int8_int8, ptr @_truncdiv_int8_uint16, ptr @_truncdiv_int8_uint32, ptr @_truncdiv_int8_uint64, ptr @_truncdiv_int8_uint8, ptr @_truncdiv_uint16_bool, ptr @_truncdiv_uint16_float32, ptr @_truncdiv_uint16_float64, ptr @_truncdiv_uint16_int16, ptr @_truncdiv_uint16_int32, ptr @_truncdiv_uint16_int64, ptr @_truncdiv_uint16_int8, ptr @_truncdiv_uint16_uint16, ptr @_truncdiv_uint16_uint32, ptr @_truncdiv_uint16_uint64, ptr @_truncdiv_uint16_uint8, ptr @_truncdiv_uint32_bool, ptr @_truncdiv_uint32_float32, ptr @_truncdiv_uint32_float64, ptr @_truncdiv_uint32_int16, ptr @_truncdiv_uint32_int32, ptr @_truncdiv_uint32_int64, ptr @_truncdiv_uint32_int8, ptr @_truncdiv_uint32_uint16, ptr @_truncdiv_uint32_uint32, ptr @_truncdiv_uint32_uint64, ptr @_truncdiv_uint32_uint8, ptr @_truncdiv_uint64_bool, ptr @_truncdiv_uint64_float32, ptr @_truncdiv_uint64_float64, ptr @_truncdiv_uint64_int16, ptr @_truncdiv_uint64_int32, ptr @_truncdiv_uint64_int64, ptr @_truncdiv_uint64_int8, ptr @_truncdiv_uint64_uint16, ptr @_truncdiv_uint64_uint32, ptr @_truncdiv_uint64_uint64, ptr @_truncdiv_uint64_uint8, ptr @_truncdiv_uint8_bool, ptr @_truncdiv_uint8_float32, ptr @_truncdiv_uint8_float64, ptr @_truncdiv_uint8_int16, ptr @_truncdiv_uint8_int32, ptr @_truncdiv_uint8_int64, ptr @_truncdiv_uint8_int8, ptr @_truncdiv_uint8_uint16, ptr @_truncdiv_uint8_uint32, ptr @_truncdiv_uint8_uint64, ptr @_truncdiv_uint8_uint8], section "llvm.metadata"

; Function Attrs: mustprogress uwtable(sync)
define void @_print([2 x i64] %0) local_unnamed_addr #0 {
  %2 = extractvalue [2 x i64] %0, 0
  %3 = inttoptr i64 %2 to ptr
  %4 = extractvalue [2 x i64] %0, 1
  %5 = tail call i64 @"\01_write"(i32 noundef 1, ptr noundef %3, i64 noundef %4)
  ret void
}

declare i64 @"\01_write"(i32 noundef, ptr noundef, i64 noundef) local_unnamed_addr #1

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_int8_to_str(i8 noundef signext %0) local_unnamed_addr #2 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #11
  %3 = icmp sgt i8 %0, -1
  %4 = tail call i8 @llvm.abs.i8(i8 %0, i1 false)
  %5 = zext i8 %4 to i64
  %6 = getelementptr inbounds i8, ptr %2, i64 31
  store i8 0, ptr %6, align 1, !tbaa !6
  %7 = icmp eq i8 %0, 0
  br i1 %7, label %8, label %10

8:                                                ; preds = %1
  %9 = getelementptr inbounds i8, ptr %2, i64 30
  store i8 48, ptr %9, align 1, !tbaa !6
  br label %10

10:                                               ; preds = %8, %1
  %11 = phi i32 [ 29, %8 ], [ 30, %1 ]
  br i1 %7, label %30, label %12

12:                                               ; preds = %10
  %13 = zext nneg i32 %11 to i64
  br label %14

14:                                               ; preds = %14, %12
  %15 = phi i64 [ %13, %12 ], [ %23, %14 ]
  %16 = phi i64 [ %5, %12 ], [ %18, %14 ]
  %17 = freeze i64 %16
  %18 = udiv i64 %17, 10
  %19 = mul i64 %18, 10
  %20 = sub i64 %17, %19
  %21 = trunc nuw nsw i64 %20 to i8
  %22 = or disjoint i8 %21, 48
  %23 = add nsw i64 %15, -1
  %24 = getelementptr inbounds i8, ptr %2, i64 %15
  store i8 %22, ptr %24, align 1, !tbaa !6
  %25 = icmp ugt i64 %16, 9
  %26 = icmp sgt i64 %15, 0
  %27 = and i1 %26, %25
  br i1 %27, label %14, label %28, !llvm.loop !9

28:                                               ; preds = %14
  %29 = trunc nsw i64 %23 to i32
  br label %30

30:                                               ; preds = %28, %10
  %31 = phi i32 [ %11, %10 ], [ %29, %28 ]
  br i1 %3, label %36, label %32

32:                                               ; preds = %30
  %33 = add nsw i32 %31, -1
  %34 = sext i32 %31 to i64
  %35 = getelementptr inbounds i8, ptr %2, i64 %34
  store i8 45, ptr %35, align 1, !tbaa !6
  br label %36

36:                                               ; preds = %30, %32
  %37 = phi i32 [ %33, %32 ], [ %31, %30 ]
  %38 = sub nsw i32 30, %37
  %39 = sext i32 %38 to i64
  %40 = sext i32 %37 to i64
  %41 = getelementptr inbounds i8, ptr %2, i64 %40
  %42 = getelementptr inbounds i8, ptr %41, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %2, ptr nonnull align 1 %42, i64 %39, i1 false)
  %43 = ptrtoint ptr %2 to i64
  %44 = insertvalue [2 x i64] poison, i64 %43, 0
  %45 = insertvalue [2 x i64] %44, i64 %39, 1
  ret [2 x i64] %45
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_int16_to_str(i16 noundef signext %0) local_unnamed_addr #2 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #11
  %3 = icmp sgt i16 %0, -1
  %4 = tail call i16 @llvm.abs.i16(i16 %0, i1 false)
  %5 = zext i16 %4 to i64
  %6 = getelementptr inbounds i8, ptr %2, i64 31
  store i8 0, ptr %6, align 1, !tbaa !6
  %7 = icmp eq i16 %0, 0
  br i1 %7, label %8, label %10

8:                                                ; preds = %1
  %9 = getelementptr inbounds i8, ptr %2, i64 30
  store i8 48, ptr %9, align 1, !tbaa !6
  br label %10

10:                                               ; preds = %8, %1
  %11 = phi i32 [ 29, %8 ], [ 30, %1 ]
  br i1 %7, label %30, label %12

12:                                               ; preds = %10
  %13 = zext nneg i32 %11 to i64
  br label %14

14:                                               ; preds = %14, %12
  %15 = phi i64 [ %13, %12 ], [ %23, %14 ]
  %16 = phi i64 [ %5, %12 ], [ %18, %14 ]
  %17 = freeze i64 %16
  %18 = udiv i64 %17, 10
  %19 = mul i64 %18, 10
  %20 = sub i64 %17, %19
  %21 = trunc nuw nsw i64 %20 to i8
  %22 = or disjoint i8 %21, 48
  %23 = add nsw i64 %15, -1
  %24 = getelementptr inbounds i8, ptr %2, i64 %15
  store i8 %22, ptr %24, align 1, !tbaa !6
  %25 = icmp ugt i64 %16, 9
  %26 = icmp sgt i64 %15, 0
  %27 = and i1 %26, %25
  br i1 %27, label %14, label %28, !llvm.loop !9

28:                                               ; preds = %14
  %29 = trunc nsw i64 %23 to i32
  br label %30

30:                                               ; preds = %28, %10
  %31 = phi i32 [ %11, %10 ], [ %29, %28 ]
  br i1 %3, label %36, label %32

32:                                               ; preds = %30
  %33 = add nsw i32 %31, -1
  %34 = sext i32 %31 to i64
  %35 = getelementptr inbounds i8, ptr %2, i64 %34
  store i8 45, ptr %35, align 1, !tbaa !6
  br label %36

36:                                               ; preds = %30, %32
  %37 = phi i32 [ %33, %32 ], [ %31, %30 ]
  %38 = sub nsw i32 30, %37
  %39 = sext i32 %38 to i64
  %40 = sext i32 %37 to i64
  %41 = getelementptr inbounds i8, ptr %2, i64 %40
  %42 = getelementptr inbounds i8, ptr %41, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %2, ptr nonnull align 1 %42, i64 %39, i1 false)
  %43 = ptrtoint ptr %2 to i64
  %44 = insertvalue [2 x i64] poison, i64 %43, 0
  %45 = insertvalue [2 x i64] %44, i64 %39, 1
  ret [2 x i64] %45
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_int32_to_str(i32 noundef %0) local_unnamed_addr #2 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #11
  %3 = icmp sgt i32 %0, -1
  %4 = tail call i32 @llvm.abs.i32(i32 %0, i1 false)
  %5 = zext i32 %4 to i64
  %6 = getelementptr inbounds i8, ptr %2, i64 31
  store i8 0, ptr %6, align 1, !tbaa !6
  %7 = icmp eq i32 %0, 0
  br i1 %7, label %8, label %10

8:                                                ; preds = %1
  %9 = getelementptr inbounds i8, ptr %2, i64 30
  store i8 48, ptr %9, align 1, !tbaa !6
  br label %10

10:                                               ; preds = %8, %1
  %11 = phi i32 [ 29, %8 ], [ 30, %1 ]
  br i1 %7, label %30, label %12

12:                                               ; preds = %10
  %13 = zext nneg i32 %11 to i64
  br label %14

14:                                               ; preds = %14, %12
  %15 = phi i64 [ %13, %12 ], [ %23, %14 ]
  %16 = phi i64 [ %5, %12 ], [ %18, %14 ]
  %17 = freeze i64 %16
  %18 = udiv i64 %17, 10
  %19 = mul i64 %18, 10
  %20 = sub i64 %17, %19
  %21 = trunc nuw nsw i64 %20 to i8
  %22 = or disjoint i8 %21, 48
  %23 = add nsw i64 %15, -1
  %24 = getelementptr inbounds i8, ptr %2, i64 %15
  store i8 %22, ptr %24, align 1, !tbaa !6
  %25 = icmp ugt i64 %16, 9
  %26 = icmp sgt i64 %15, 0
  %27 = and i1 %26, %25
  br i1 %27, label %14, label %28, !llvm.loop !9

28:                                               ; preds = %14
  %29 = trunc nsw i64 %23 to i32
  br label %30

30:                                               ; preds = %28, %10
  %31 = phi i32 [ %11, %10 ], [ %29, %28 ]
  br i1 %3, label %36, label %32

32:                                               ; preds = %30
  %33 = add nsw i32 %31, -1
  %34 = sext i32 %31 to i64
  %35 = getelementptr inbounds i8, ptr %2, i64 %34
  store i8 45, ptr %35, align 1, !tbaa !6
  br label %36

36:                                               ; preds = %30, %32
  %37 = phi i32 [ %33, %32 ], [ %31, %30 ]
  %38 = sub nsw i32 30, %37
  %39 = sext i32 %38 to i64
  %40 = sext i32 %37 to i64
  %41 = getelementptr inbounds i8, ptr %2, i64 %40
  %42 = getelementptr inbounds i8, ptr %41, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %2, ptr nonnull align 1 %42, i64 %39, i1 false)
  %43 = ptrtoint ptr %2 to i64
  %44 = insertvalue [2 x i64] poison, i64 %43, 0
  %45 = insertvalue [2 x i64] %44, i64 %39, 1
  ret [2 x i64] %45
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_int64_to_str(i64 noundef %0) local_unnamed_addr #2 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #11
  %3 = icmp sgt i64 %0, -1
  %4 = tail call i64 @llvm.abs.i64(i64 %0, i1 true)
  %5 = getelementptr inbounds i8, ptr %2, i64 31
  store i8 0, ptr %5, align 1, !tbaa !6
  %6 = icmp eq i64 %0, 0
  br i1 %6, label %7, label %9

7:                                                ; preds = %1
  %8 = getelementptr inbounds i8, ptr %2, i64 30
  store i8 48, ptr %8, align 1, !tbaa !6
  br label %9

9:                                                ; preds = %7, %1
  %10 = phi i32 [ 29, %7 ], [ 30, %1 ]
  br i1 %6, label %29, label %11

11:                                               ; preds = %9
  %12 = zext nneg i32 %10 to i64
  br label %13

13:                                               ; preds = %13, %11
  %14 = phi i64 [ %12, %11 ], [ %22, %13 ]
  %15 = phi i64 [ %4, %11 ], [ %17, %13 ]
  %16 = freeze i64 %15
  %17 = udiv i64 %16, 10
  %18 = mul i64 %17, 10
  %19 = sub i64 %16, %18
  %20 = trunc nuw nsw i64 %19 to i8
  %21 = or disjoint i8 %20, 48
  %22 = add nsw i64 %14, -1
  %23 = getelementptr inbounds i8, ptr %2, i64 %14
  store i8 %21, ptr %23, align 1, !tbaa !6
  %24 = icmp ugt i64 %15, 9
  %25 = icmp sgt i64 %14, 0
  %26 = and i1 %25, %24
  br i1 %26, label %13, label %27, !llvm.loop !9

27:                                               ; preds = %13
  %28 = trunc nsw i64 %22 to i32
  br label %29

29:                                               ; preds = %27, %9
  %30 = phi i32 [ %10, %9 ], [ %28, %27 ]
  br i1 %3, label %35, label %31

31:                                               ; preds = %29
  %32 = add nsw i32 %30, -1
  %33 = sext i32 %30 to i64
  %34 = getelementptr inbounds i8, ptr %2, i64 %33
  store i8 45, ptr %34, align 1, !tbaa !6
  br label %35

35:                                               ; preds = %29, %31
  %36 = phi i32 [ %32, %31 ], [ %30, %29 ]
  %37 = sub nsw i32 30, %36
  %38 = sext i32 %37 to i64
  %39 = sext i32 %36 to i64
  %40 = getelementptr inbounds i8, ptr %2, i64 %39
  %41 = getelementptr inbounds i8, ptr %40, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %2, ptr nonnull align 1 %41, i64 %38, i1 false)
  %42 = ptrtoint ptr %2 to i64
  %43 = insertvalue [2 x i64] poison, i64 %42, 0
  %44 = insertvalue [2 x i64] %43, i64 %38, 1
  ret [2 x i64] %44
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_uint8_to_str(i8 noundef zeroext %0) local_unnamed_addr #2 {
  %2 = zext i8 %0 to i64
  %3 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #11
  %4 = getelementptr inbounds i8, ptr %3, i64 31
  store i8 0, ptr %4, align 1, !tbaa !6
  %5 = icmp eq i8 %0, 0
  br i1 %5, label %6, label %8

6:                                                ; preds = %1
  %7 = getelementptr inbounds i8, ptr %3, i64 30
  store i8 48, ptr %7, align 1, !tbaa !6
  br label %8

8:                                                ; preds = %6, %1
  %9 = phi i32 [ 29, %6 ], [ 30, %1 ]
  br i1 %5, label %28, label %10

10:                                               ; preds = %8
  %11 = zext nneg i32 %9 to i64
  br label %12

12:                                               ; preds = %12, %10
  %13 = phi i64 [ %11, %10 ], [ %21, %12 ]
  %14 = phi i64 [ %2, %10 ], [ %16, %12 ]
  %15 = freeze i64 %14
  %16 = udiv i64 %15, 10
  %17 = mul i64 %16, 10
  %18 = sub i64 %15, %17
  %19 = trunc nuw nsw i64 %18 to i8
  %20 = or disjoint i8 %19, 48
  %21 = add nsw i64 %13, -1
  %22 = getelementptr inbounds i8, ptr %3, i64 %13
  store i8 %20, ptr %22, align 1, !tbaa !6
  %23 = icmp ugt i64 %14, 9
  %24 = icmp sgt i64 %13, 0
  %25 = and i1 %24, %23
  br i1 %25, label %12, label %26, !llvm.loop !12

26:                                               ; preds = %12
  %27 = trunc nsw i64 %21 to i32
  br label %28

28:                                               ; preds = %8, %26
  %29 = phi i32 [ %9, %8 ], [ %27, %26 ]
  %30 = sub nsw i32 30, %29
  %31 = sext i32 %30 to i64
  %32 = sext i32 %29 to i64
  %33 = getelementptr inbounds i8, ptr %3, i64 %32
  %34 = getelementptr inbounds i8, ptr %33, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %3, ptr nonnull align 1 %34, i64 %31, i1 false)
  %35 = ptrtoint ptr %3 to i64
  %36 = insertvalue [2 x i64] poison, i64 %35, 0
  %37 = insertvalue [2 x i64] %36, i64 %31, 1
  ret [2 x i64] %37
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_uint16_to_str(i16 noundef zeroext %0) local_unnamed_addr #2 {
  %2 = zext i16 %0 to i64
  %3 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #11
  %4 = getelementptr inbounds i8, ptr %3, i64 31
  store i8 0, ptr %4, align 1, !tbaa !6
  %5 = icmp eq i16 %0, 0
  br i1 %5, label %6, label %8

6:                                                ; preds = %1
  %7 = getelementptr inbounds i8, ptr %3, i64 30
  store i8 48, ptr %7, align 1, !tbaa !6
  br label %8

8:                                                ; preds = %6, %1
  %9 = phi i32 [ 29, %6 ], [ 30, %1 ]
  br i1 %5, label %28, label %10

10:                                               ; preds = %8
  %11 = zext nneg i32 %9 to i64
  br label %12

12:                                               ; preds = %12, %10
  %13 = phi i64 [ %11, %10 ], [ %21, %12 ]
  %14 = phi i64 [ %2, %10 ], [ %16, %12 ]
  %15 = freeze i64 %14
  %16 = udiv i64 %15, 10
  %17 = mul i64 %16, 10
  %18 = sub i64 %15, %17
  %19 = trunc nuw nsw i64 %18 to i8
  %20 = or disjoint i8 %19, 48
  %21 = add nsw i64 %13, -1
  %22 = getelementptr inbounds i8, ptr %3, i64 %13
  store i8 %20, ptr %22, align 1, !tbaa !6
  %23 = icmp ugt i64 %14, 9
  %24 = icmp sgt i64 %13, 0
  %25 = and i1 %24, %23
  br i1 %25, label %12, label %26, !llvm.loop !12

26:                                               ; preds = %12
  %27 = trunc nsw i64 %21 to i32
  br label %28

28:                                               ; preds = %8, %26
  %29 = phi i32 [ %9, %8 ], [ %27, %26 ]
  %30 = sub nsw i32 30, %29
  %31 = sext i32 %30 to i64
  %32 = sext i32 %29 to i64
  %33 = getelementptr inbounds i8, ptr %3, i64 %32
  %34 = getelementptr inbounds i8, ptr %33, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %3, ptr nonnull align 1 %34, i64 %31, i1 false)
  %35 = ptrtoint ptr %3 to i64
  %36 = insertvalue [2 x i64] poison, i64 %35, 0
  %37 = insertvalue [2 x i64] %36, i64 %31, 1
  ret [2 x i64] %37
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_uint32_to_str(i32 noundef %0) local_unnamed_addr #2 {
  %2 = zext i32 %0 to i64
  %3 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #11
  %4 = getelementptr inbounds i8, ptr %3, i64 31
  store i8 0, ptr %4, align 1, !tbaa !6
  %5 = icmp eq i32 %0, 0
  br i1 %5, label %6, label %8

6:                                                ; preds = %1
  %7 = getelementptr inbounds i8, ptr %3, i64 30
  store i8 48, ptr %7, align 1, !tbaa !6
  br label %8

8:                                                ; preds = %6, %1
  %9 = phi i32 [ 29, %6 ], [ 30, %1 ]
  br i1 %5, label %28, label %10

10:                                               ; preds = %8
  %11 = zext nneg i32 %9 to i64
  br label %12

12:                                               ; preds = %12, %10
  %13 = phi i64 [ %11, %10 ], [ %21, %12 ]
  %14 = phi i64 [ %2, %10 ], [ %16, %12 ]
  %15 = freeze i64 %14
  %16 = udiv i64 %15, 10
  %17 = mul i64 %16, 10
  %18 = sub i64 %15, %17
  %19 = trunc nuw nsw i64 %18 to i8
  %20 = or disjoint i8 %19, 48
  %21 = add nsw i64 %13, -1
  %22 = getelementptr inbounds i8, ptr %3, i64 %13
  store i8 %20, ptr %22, align 1, !tbaa !6
  %23 = icmp ugt i64 %14, 9
  %24 = icmp sgt i64 %13, 0
  %25 = and i1 %24, %23
  br i1 %25, label %12, label %26, !llvm.loop !12

26:                                               ; preds = %12
  %27 = trunc nsw i64 %21 to i32
  br label %28

28:                                               ; preds = %8, %26
  %29 = phi i32 [ %9, %8 ], [ %27, %26 ]
  %30 = sub nsw i32 30, %29
  %31 = sext i32 %30 to i64
  %32 = sext i32 %29 to i64
  %33 = getelementptr inbounds i8, ptr %3, i64 %32
  %34 = getelementptr inbounds i8, ptr %33, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %3, ptr nonnull align 1 %34, i64 %31, i1 false)
  %35 = ptrtoint ptr %3 to i64
  %36 = insertvalue [2 x i64] poison, i64 %35, 0
  %37 = insertvalue [2 x i64] %36, i64 %31, 1
  ret [2 x i64] %37
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_uint64_to_str(i64 noundef %0) local_unnamed_addr #2 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #11
  %3 = getelementptr inbounds i8, ptr %2, i64 31
  store i8 0, ptr %3, align 1, !tbaa !6
  %4 = icmp eq i64 %0, 0
  br i1 %4, label %5, label %7

5:                                                ; preds = %1
  %6 = getelementptr inbounds i8, ptr %2, i64 30
  store i8 48, ptr %6, align 1, !tbaa !6
  br label %7

7:                                                ; preds = %5, %1
  %8 = phi i32 [ 29, %5 ], [ 30, %1 ]
  br i1 %4, label %27, label %9

9:                                                ; preds = %7
  %10 = zext nneg i32 %8 to i64
  br label %11

11:                                               ; preds = %11, %9
  %12 = phi i64 [ %10, %9 ], [ %20, %11 ]
  %13 = phi i64 [ %0, %9 ], [ %15, %11 ]
  %14 = freeze i64 %13
  %15 = udiv i64 %14, 10
  %16 = mul i64 %15, 10
  %17 = sub i64 %14, %16
  %18 = trunc nuw nsw i64 %17 to i8
  %19 = or disjoint i8 %18, 48
  %20 = add nsw i64 %12, -1
  %21 = getelementptr inbounds i8, ptr %2, i64 %12
  store i8 %19, ptr %21, align 1, !tbaa !6
  %22 = icmp ugt i64 %13, 9
  %23 = icmp sgt i64 %12, 0
  %24 = and i1 %23, %22
  br i1 %24, label %11, label %25, !llvm.loop !12

25:                                               ; preds = %11
  %26 = trunc nsw i64 %20 to i32
  br label %27

27:                                               ; preds = %7, %25
  %28 = phi i32 [ %8, %7 ], [ %26, %25 ]
  %29 = sub nsw i32 30, %28
  %30 = sext i32 %29 to i64
  %31 = sext i32 %28 to i64
  %32 = getelementptr inbounds i8, ptr %2, i64 %31
  %33 = getelementptr inbounds i8, ptr %32, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %2, ptr nonnull align 1 %33, i64 %30, i1 false)
  %34 = ptrtoint ptr %2 to i64
  %35 = insertvalue [2 x i64] poison, i64 %34, 0
  %36 = insertvalue [2 x i64] %35, i64 %30, 1
  ret [2 x i64] %36
}

; Function Attrs: mustprogress nofree nounwind uwtable(sync)
define [2 x i64] @_float32_to_str(float noundef %0) local_unnamed_addr #3 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #11
  %3 = fpext float %0 to double
  %4 = tail call i32 (ptr, i64, ptr, ...) @snprintf(ptr noundef nonnull dereferenceable(1) %2, i64 noundef 32, ptr noundef nonnull @.str, double noundef %3) #12
  %5 = tail call i32 @llvm.smax.i32(i32 %4, i32 0)
  %6 = zext nneg i32 %5 to i64
  %7 = ptrtoint ptr %2 to i64
  %8 = insertvalue [2 x i64] poison, i64 %7, 0
  %9 = insertvalue [2 x i64] %8, i64 %6, 1
  ret [2 x i64] %9
}

; Function Attrs: mustprogress nofree nounwind willreturn allockind("alloc,uninitialized") allocsize(0) memory(inaccessiblemem: readwrite)
declare noalias noundef ptr @malloc(i64 noundef) local_unnamed_addr #4

; Function Attrs: nofree nounwind
declare noundef i32 @snprintf(ptr noalias nocapture noundef writeonly, i64 noundef, ptr nocapture noundef readonly, ...) local_unnamed_addr #5

; Function Attrs: mustprogress nofree nounwind uwtable(sync)
define [2 x i64] @_float64_to_str(double noundef %0) local_unnamed_addr #3 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #11
  %3 = tail call i32 (ptr, i64, ptr, ...) @snprintf(ptr noundef nonnull dereferenceable(1) %2, i64 noundef 32, ptr noundef nonnull @.str, double noundef %0) #12
  %4 = tail call i32 @llvm.smax.i32(i32 %3, i32 0)
  %5 = zext nneg i32 %4 to i64
  %6 = ptrtoint ptr %2 to i64
  %7 = insertvalue [2 x i64] poison, i64 %6, 0
  %8 = insertvalue [2 x i64] %7, i64 %5, 1
  ret [2 x i64] %8
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable(sync)
define [2 x i64] @_bool_to_str(i1 noundef zeroext %0) local_unnamed_addr #6 {
  %2 = select i1 %0, i64 4, i64 5
  %3 = select i1 %0, i64 ptrtoint (ptr @.str.1 to i64), i64 ptrtoint (ptr @.str.2 to i64)
  %4 = insertvalue [2 x i64] poison, i64 %3, 0
  %5 = insertvalue [2 x i64] %4, i64 %2, 1
  ret [2 x i64] %5
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable(sync)
define [2 x i64] @_str_to_str([2 x i64] returned %0) local_unnamed_addr #6 {
  ret [2 x i64] %0
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_add_int8_int8(i8 noundef signext %0, i8 noundef signext %1) #7 {
  %3 = add i8 %1, %0
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_add_int8_int16(i8 noundef signext %0, i16 noundef signext %1) #7 {
  %3 = sext i8 %0 to i16
  %4 = add i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_int8_int32(i8 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i8 %0 to i32
  %4 = add nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int8_int64(i8 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = add nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_add_int8_uint8(i8 noundef signext %0, i8 noundef zeroext %1) #7 {
  %3 = add i8 %1, %0
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_add_int8_uint16(i8 noundef signext %0, i16 noundef zeroext %1) #7 {
  %3 = sext i8 %0 to i16
  %4 = add i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_int8_uint32(i8 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i8 %0 to i32
  %4 = add nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int8_uint64(i8 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = add nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_int8_float32(i8 noundef signext %0, float noundef %1) #7 {
  %3 = sitofp i8 %0 to float
  %4 = fadd float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_int8_float64(i8 noundef signext %0, double noundef %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = fadd double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_int8_bool(i8 noundef signext %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fadd double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_add_int16_int8(i16 noundef signext %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i16
  %4 = add i16 %3, %0
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_add_int16_int16(i16 noundef signext %0, i16 noundef signext %1) #7 {
  %3 = add i16 %1, %0
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_int16_int32(i16 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i16 %0 to i32
  %4 = add nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int16_int64(i16 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = add nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_add_int16_uint8(i16 noundef signext %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i16
  %4 = add i16 %3, %0
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_add_int16_uint16(i16 noundef signext %0, i16 noundef zeroext %1) #7 {
  %3 = add i16 %1, %0
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_int16_uint32(i16 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i16 %0 to i32
  %4 = add nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int16_uint64(i16 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = add nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_int16_float32(i16 noundef signext %0, float noundef %1) #7 {
  %3 = sitofp i16 %0 to float
  %4 = fadd float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_int16_float64(i16 noundef signext %0, double noundef %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = fadd double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_int16_bool(i16 noundef signext %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fadd double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_int32_int8(i32 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i32
  %4 = add nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_int32_int16(i32 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i32
  %4 = add nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_int32_int32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = add nsw i32 %1, %0
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int32_int64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = add nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_int32_uint8(i32 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i32
  %4 = add nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_int32_uint16(i32 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i32
  %4 = add nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_int32_uint32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = add nsw i32 %1, %0
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int32_uint64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = add nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_int32_float32(i32 noundef %0, float noundef %1) #7 {
  %3 = sitofp i32 %0 to float
  %4 = fadd float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_int32_float64(i32 noundef %0, double noundef %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = fadd double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_int32_bool(i32 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fadd double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int64_int8(i64 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i64
  %4 = add nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int64_int16(i64 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i64
  %4 = add nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int64_int32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = sext i32 %1 to i64
  %4 = add nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int64_int64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = add nsw i64 %1, %0
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int64_uint8(i64 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i64
  %4 = add nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int64_uint16(i64 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i64
  %4 = add nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int64_uint32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = zext i32 %1 to i64
  %4 = add nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_int64_uint64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = add nsw i64 %1, %0
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_int64_float32(i64 noundef %0, float noundef %1) #7 {
  %3 = sitofp i64 %0 to float
  %4 = fadd float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_int64_float64(i64 noundef %0, double noundef %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = fadd double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_int64_bool(i64 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fadd double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_add_uint8_int8(i8 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = add i8 %1, %0
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_add_uint8_int16(i8 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = zext i8 %0 to i16
  %4 = add i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_uint8_int32(i8 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i8 %0 to i32
  %4 = add nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint8_int64(i8 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = add nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i8 @_add_uint8_uint8(i8 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = add i8 %1, %0
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_add_uint8_uint16(i8 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = zext i8 %0 to i16
  %4 = add i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_uint8_uint32(i8 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i8 %0 to i32
  %4 = add i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint8_uint64(i8 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = add i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_uint8_float32(i8 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i8 %0 to float
  %4 = fadd float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_uint8_float64(i8 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = fadd double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_uint8_bool(i8 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fadd double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_add_uint16_int8(i16 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i16
  %4 = add i16 %3, %0
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_add_uint16_int16(i16 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = add i16 %1, %0
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_uint16_int32(i16 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i16 %0 to i32
  %4 = add nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint16_int64(i16 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i16 %0 to i64
  %4 = add nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_add_uint16_uint8(i16 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i16
  %4 = add i16 %3, %0
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_add_uint16_uint16(i16 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = add i16 %1, %0
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_uint16_uint32(i16 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i16 %0 to i32
  %4 = add i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint16_uint64(i16 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i16 %0 to i64
  %4 = add i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_uint16_float32(i16 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i16 %0 to float
  %4 = fadd float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_uint16_float64(i16 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = fadd double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_uint16_bool(i16 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fadd double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_uint32_int8(i32 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i32
  %4 = add nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_uint32_int16(i32 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i32
  %4 = add nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_uint32_int32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = add nsw i32 %1, %0
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint32_int64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = zext i32 %0 to i64
  %4 = add nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_uint32_uint8(i32 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i32
  %4 = add i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_uint32_uint16(i32 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i32
  %4 = add i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_uint32_uint32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = add i32 %1, %0
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint32_uint64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = zext i32 %0 to i64
  %4 = add i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_uint32_float32(i32 noundef %0, float noundef %1) #7 {
  %3 = uitofp i32 %0 to float
  %4 = fadd float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_uint32_float64(i32 noundef %0, double noundef %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = fadd double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_uint32_bool(i32 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fadd double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint64_int8(i64 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i64
  %4 = add nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint64_int16(i64 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i64
  %4 = add nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint64_int32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = sext i32 %1 to i64
  %4 = add nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint64_int64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = add nsw i64 %1, %0
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint64_uint8(i64 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i64
  %4 = add i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint64_uint16(i64 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i64
  %4 = add i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint64_uint32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = zext i32 %1 to i64
  %4 = add i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_uint64_uint64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = add i64 %1, %0
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_uint64_float32(i64 noundef %0, float noundef %1) #7 {
  %3 = uitofp i64 %0 to float
  %4 = fadd float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_uint64_float64(i64 noundef %0, double noundef %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = fadd double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_uint64_bool(i64 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fadd double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_float32_int8(float noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %1 to float
  %4 = fadd float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_float32_int16(float noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %1 to float
  %4 = fadd float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_float32_int32(float noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %1 to float
  %4 = fadd float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_float32_int64(float noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %1 to float
  %4 = fadd float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_float32_uint8(float noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %1 to float
  %4 = fadd float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_float32_uint16(float noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %1 to float
  %4 = fadd float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_float32_uint32(float noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %1 to float
  %4 = fadd float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_float32_uint64(float noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %1 to float
  %4 = fadd float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_float32_float32(float noundef %0, float noundef %1) #7 {
  %3 = fadd float %0, %1
  ret float %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float32_float64(float noundef %0, double noundef %1) #7 {
  %3 = fpext float %0 to double
  %4 = fadd double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_float32_bool(float noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %1 to float
  %4 = fadd float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_int8(double noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %1 to double
  %4 = fadd double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_int16(double noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %1 to double
  %4 = fadd double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_int32(double noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %1 to double
  %4 = fadd double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_int64(double noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %1 to double
  %4 = fadd double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_uint8(double noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %1 to double
  %4 = fadd double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_uint16(double noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %1 to double
  %4 = fadd double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_uint32(double noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %1 to double
  %4 = fadd double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_uint64(double noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %1 to double
  %4 = fadd double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_float32(double noundef %0, float noundef %1) #7 {
  %3 = fpext float %1 to double
  %4 = fadd double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_float64(double noundef %0, double noundef %1) #7 {
  %3 = fadd double %0, %1
  ret double %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_float64_bool(double noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %1 to double
  %4 = fadd double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_add_bool_int8(i1 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = zext i1 %0 to i8
  %4 = add i8 %3, %1
  ret i8 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_add_bool_int16(i1 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = zext i1 %0 to i16
  %4 = add i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_bool_int32(i1 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i1 %0 to i32
  %4 = add nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_bool_int64(i1 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i1 %0 to i64
  %4 = add nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i8 @_add_bool_uint8(i1 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = zext i1 %0 to i8
  %4 = add i8 %3, %1
  ret i8 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_add_bool_uint16(i1 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = zext i1 %0 to i16
  %4 = add i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_add_bool_uint32(i1 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i1 %0 to i32
  %4 = add i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_add_bool_uint64(i1 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i1 %0 to i64
  %4 = add i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_add_bool_float32(i1 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i1 %0 to float
  %4 = fadd float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_add_bool_float64(i1 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = fadd double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_add_bool_bool(i1 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = zext i1 %0 to i8
  %4 = zext i1 %1 to i8
  %5 = add nuw nsw i8 %4, %3
  ret i8 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_sub_int8_int8(i8 noundef signext %0, i8 noundef signext %1) #7 {
  %3 = sub i8 %0, %1
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_sub_int8_int16(i8 noundef signext %0, i16 noundef signext %1) #7 {
  %3 = sext i8 %0 to i16
  %4 = sub i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_int8_int32(i8 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i8 %0 to i32
  %4 = sub nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int8_int64(i8 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = sub nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_sub_int8_uint8(i8 noundef signext %0, i8 noundef zeroext %1) #7 {
  %3 = sub i8 %0, %1
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_sub_int8_uint16(i8 noundef signext %0, i16 noundef zeroext %1) #7 {
  %3 = sext i8 %0 to i16
  %4 = sub i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_int8_uint32(i8 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i8 %0 to i32
  %4 = sub nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int8_uint64(i8 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = sub nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_int8_float32(i8 noundef signext %0, float noundef %1) #7 {
  %3 = sitofp i8 %0 to float
  %4 = fsub float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_int8_float64(i8 noundef signext %0, double noundef %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = fsub double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_int8_bool(i8 noundef signext %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fsub double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_sub_int16_int8(i16 noundef signext %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i16
  %4 = sub i16 %0, %3
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_sub_int16_int16(i16 noundef signext %0, i16 noundef signext %1) #7 {
  %3 = sub i16 %0, %1
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_int16_int32(i16 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i16 %0 to i32
  %4 = sub nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int16_int64(i16 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = sub nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_sub_int16_uint8(i16 noundef signext %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i16
  %4 = sub i16 %0, %3
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_sub_int16_uint16(i16 noundef signext %0, i16 noundef zeroext %1) #7 {
  %3 = sub i16 %0, %1
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_int16_uint32(i16 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i16 %0 to i32
  %4 = sub nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int16_uint64(i16 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = sub nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_int16_float32(i16 noundef signext %0, float noundef %1) #7 {
  %3 = sitofp i16 %0 to float
  %4 = fsub float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_int16_float64(i16 noundef signext %0, double noundef %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = fsub double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_int16_bool(i16 noundef signext %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fsub double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_int32_int8(i32 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i32
  %4 = sub nsw i32 %0, %3
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_int32_int16(i32 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i32
  %4 = sub nsw i32 %0, %3
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_int32_int32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = sub nsw i32 %0, %1
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int32_int64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = sub nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_int32_uint8(i32 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i32
  %4 = sub nsw i32 %0, %3
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_int32_uint16(i32 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i32
  %4 = sub nsw i32 %0, %3
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_int32_uint32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = sub nsw i32 %0, %1
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int32_uint64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = sub nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_int32_float32(i32 noundef %0, float noundef %1) #7 {
  %3 = sitofp i32 %0 to float
  %4 = fsub float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_int32_float64(i32 noundef %0, double noundef %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = fsub double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_int32_bool(i32 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fsub double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int64_int8(i64 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i64
  %4 = sub nsw i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int64_int16(i64 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i64
  %4 = sub nsw i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int64_int32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = sext i32 %1 to i64
  %4 = sub nsw i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int64_int64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = sub nsw i64 %0, %1
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int64_uint8(i64 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i64
  %4 = sub nsw i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int64_uint16(i64 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i64
  %4 = sub nsw i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int64_uint32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = zext i32 %1 to i64
  %4 = sub nsw i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_int64_uint64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = sub nsw i64 %0, %1
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_int64_float32(i64 noundef %0, float noundef %1) #7 {
  %3 = sitofp i64 %0 to float
  %4 = fsub float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_int64_float64(i64 noundef %0, double noundef %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = fsub double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_int64_bool(i64 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fsub double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_sub_uint8_int8(i8 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = sub i8 %0, %1
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_sub_uint8_int16(i8 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = zext i8 %0 to i16
  %4 = sub i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_uint8_int32(i8 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i8 %0 to i32
  %4 = sub nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint8_int64(i8 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = sub nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i8 @_sub_uint8_uint8(i8 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = sub i8 %0, %1
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_sub_uint8_uint16(i8 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = zext i8 %0 to i16
  %4 = sub i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_uint8_uint32(i8 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i8 %0 to i32
  %4 = sub i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint8_uint64(i8 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = sub i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_uint8_float32(i8 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i8 %0 to float
  %4 = fsub float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_uint8_float64(i8 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = fsub double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_uint8_bool(i8 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fsub double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_sub_uint16_int8(i16 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i16
  %4 = sub i16 %0, %3
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_sub_uint16_int16(i16 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = sub i16 %0, %1
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_uint16_int32(i16 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i16 %0 to i32
  %4 = sub nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint16_int64(i16 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i16 %0 to i64
  %4 = sub nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_sub_uint16_uint8(i16 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i16
  %4 = sub i16 %0, %3
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_sub_uint16_uint16(i16 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = sub i16 %0, %1
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_uint16_uint32(i16 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i16 %0 to i32
  %4 = sub i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint16_uint64(i16 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i16 %0 to i64
  %4 = sub i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_uint16_float32(i16 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i16 %0 to float
  %4 = fsub float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_uint16_float64(i16 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = fsub double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_uint16_bool(i16 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fsub double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_uint32_int8(i32 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i32
  %4 = sub nsw i32 %0, %3
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_uint32_int16(i32 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i32
  %4 = sub nsw i32 %0, %3
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_uint32_int32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = sub nsw i32 %0, %1
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint32_int64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = zext i32 %0 to i64
  %4 = sub nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_uint32_uint8(i32 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i32
  %4 = sub i32 %0, %3
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_uint32_uint16(i32 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i32
  %4 = sub i32 %0, %3
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_uint32_uint32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = sub i32 %0, %1
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint32_uint64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = zext i32 %0 to i64
  %4 = sub i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_uint32_float32(i32 noundef %0, float noundef %1) #7 {
  %3 = uitofp i32 %0 to float
  %4 = fsub float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_uint32_float64(i32 noundef %0, double noundef %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = fsub double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_uint32_bool(i32 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fsub double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint64_int8(i64 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i64
  %4 = sub nsw i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint64_int16(i64 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i64
  %4 = sub nsw i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint64_int32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = sext i32 %1 to i64
  %4 = sub nsw i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint64_int64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = sub nsw i64 %0, %1
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint64_uint8(i64 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i64
  %4 = sub i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint64_uint16(i64 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i64
  %4 = sub i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint64_uint32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = zext i32 %1 to i64
  %4 = sub i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_uint64_uint64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = sub i64 %0, %1
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_uint64_float32(i64 noundef %0, float noundef %1) #7 {
  %3 = uitofp i64 %0 to float
  %4 = fsub float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_uint64_float64(i64 noundef %0, double noundef %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = fsub double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_uint64_bool(i64 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fsub double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_float32_int8(float noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %1 to float
  %4 = fsub float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_float32_int16(float noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %1 to float
  %4 = fsub float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_float32_int32(float noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %1 to float
  %4 = fsub float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_float32_int64(float noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %1 to float
  %4 = fsub float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_float32_uint8(float noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %1 to float
  %4 = fsub float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_float32_uint16(float noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %1 to float
  %4 = fsub float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_float32_uint32(float noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %1 to float
  %4 = fsub float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_float32_uint64(float noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %1 to float
  %4 = fsub float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_float32_float32(float noundef %0, float noundef %1) #7 {
  %3 = fsub float %0, %1
  ret float %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float32_float64(float noundef %0, double noundef %1) #7 {
  %3 = fpext float %0 to double
  %4 = fsub double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_float32_bool(float noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %1 to float
  %4 = fsub float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_int8(double noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %1 to double
  %4 = fsub double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_int16(double noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %1 to double
  %4 = fsub double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_int32(double noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %1 to double
  %4 = fsub double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_int64(double noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %1 to double
  %4 = fsub double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_uint8(double noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %1 to double
  %4 = fsub double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_uint16(double noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %1 to double
  %4 = fsub double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_uint32(double noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %1 to double
  %4 = fsub double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_uint64(double noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %1 to double
  %4 = fsub double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_float32(double noundef %0, float noundef %1) #7 {
  %3 = fpext float %1 to double
  %4 = fsub double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_float64(double noundef %0, double noundef %1) #7 {
  %3 = fsub double %0, %1
  ret double %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_float64_bool(double noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %1 to double
  %4 = fsub double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_sub_bool_int8(i1 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = zext i1 %0 to i8
  %4 = sub i8 %3, %1
  ret i8 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_sub_bool_int16(i1 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = zext i1 %0 to i16
  %4 = sub i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_bool_int32(i1 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i1 %0 to i32
  %4 = sub nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_bool_int64(i1 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i1 %0 to i64
  %4 = sub nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i8 @_sub_bool_uint8(i1 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = zext i1 %0 to i8
  %4 = sub i8 %3, %1
  ret i8 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_sub_bool_uint16(i1 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = zext i1 %0 to i16
  %4 = sub i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_sub_bool_uint32(i1 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i1 %0 to i32
  %4 = sub i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_sub_bool_uint64(i1 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i1 %0 to i64
  %4 = sub i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_sub_bool_float32(i1 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i1 %0 to float
  %4 = fsub float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_sub_bool_float64(i1 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = fsub double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_sub_bool_bool(i1 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = zext i1 %0 to i8
  %4 = sext i1 %1 to i8
  %5 = add nsw i8 %4, %3
  ret i8 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_mul_int8_int8(i8 noundef signext %0, i8 noundef signext %1) #7 {
  %3 = mul i8 %1, %0
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_mul_int8_int16(i8 noundef signext %0, i16 noundef signext %1) #7 {
  %3 = sext i8 %0 to i16
  %4 = mul i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_int8_int32(i8 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i8 %0 to i32
  %4 = mul nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int8_int64(i8 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = mul nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_mul_int8_uint8(i8 noundef signext %0, i8 noundef zeroext %1) #7 {
  %3 = mul i8 %1, %0
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_mul_int8_uint16(i8 noundef signext %0, i16 noundef zeroext %1) #7 {
  %3 = sext i8 %0 to i16
  %4 = mul i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_int8_uint32(i8 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i8 %0 to i32
  %4 = mul nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int8_uint64(i8 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = mul nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_int8_float32(i8 noundef signext %0, float noundef %1) #7 {
  %3 = sitofp i8 %0 to float
  %4 = fmul float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_int8_float64(i8 noundef signext %0, double noundef %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = fmul double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_int8_bool(i8 noundef signext %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fmul double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_mul_int16_int8(i16 noundef signext %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i16
  %4 = mul i16 %3, %0
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_mul_int16_int16(i16 noundef signext %0, i16 noundef signext %1) #7 {
  %3 = mul i16 %1, %0
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_int16_int32(i16 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i16 %0 to i32
  %4 = mul nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int16_int64(i16 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = mul nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_mul_int16_uint8(i16 noundef signext %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i16
  %4 = mul i16 %3, %0
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_mul_int16_uint16(i16 noundef signext %0, i16 noundef zeroext %1) #7 {
  %3 = mul i16 %1, %0
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_int16_uint32(i16 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i16 %0 to i32
  %4 = mul nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int16_uint64(i16 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = mul nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_int16_float32(i16 noundef signext %0, float noundef %1) #7 {
  %3 = sitofp i16 %0 to float
  %4 = fmul float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_int16_float64(i16 noundef signext %0, double noundef %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = fmul double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_int16_bool(i16 noundef signext %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fmul double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_int32_int8(i32 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i32
  %4 = mul nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_int32_int16(i32 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i32
  %4 = mul nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_int32_int32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = mul nsw i32 %1, %0
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int32_int64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = mul nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_int32_uint8(i32 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i32
  %4 = mul nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_int32_uint16(i32 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i32
  %4 = mul nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_int32_uint32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = mul nsw i32 %1, %0
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int32_uint64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = mul nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_int32_float32(i32 noundef %0, float noundef %1) #7 {
  %3 = sitofp i32 %0 to float
  %4 = fmul float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_int32_float64(i32 noundef %0, double noundef %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = fmul double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_int32_bool(i32 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fmul double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int64_int8(i64 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i64
  %4 = mul nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int64_int16(i64 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i64
  %4 = mul nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int64_int32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = sext i32 %1 to i64
  %4 = mul nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int64_int64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = mul nsw i64 %1, %0
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int64_uint8(i64 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i64
  %4 = mul nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int64_uint16(i64 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i64
  %4 = mul nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int64_uint32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = zext i32 %1 to i64
  %4 = mul nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_int64_uint64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = mul nsw i64 %1, %0
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_int64_float32(i64 noundef %0, float noundef %1) #7 {
  %3 = sitofp i64 %0 to float
  %4 = fmul float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_int64_float64(i64 noundef %0, double noundef %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = fmul double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_int64_bool(i64 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fmul double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_mul_uint8_int8(i8 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = mul i8 %1, %0
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_mul_uint8_int16(i8 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = zext i8 %0 to i16
  %4 = mul i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_uint8_int32(i8 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i8 %0 to i32
  %4 = mul nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint8_int64(i8 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = mul nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i8 @_mul_uint8_uint8(i8 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = mul i8 %1, %0
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_mul_uint8_uint16(i8 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = zext i8 %0 to i16
  %4 = mul i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_uint8_uint32(i8 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i8 %0 to i32
  %4 = mul i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint8_uint64(i8 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = mul i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_uint8_float32(i8 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i8 %0 to float
  %4 = fmul float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_uint8_float64(i8 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = fmul double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_uint8_bool(i8 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fmul double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_mul_uint16_int8(i16 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i16
  %4 = mul i16 %3, %0
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_mul_uint16_int16(i16 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = mul i16 %1, %0
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_uint16_int32(i16 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i16 %0 to i32
  %4 = mul nsw i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint16_int64(i16 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i16 %0 to i64
  %4 = mul nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_mul_uint16_uint8(i16 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i16
  %4 = mul i16 %3, %0
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_mul_uint16_uint16(i16 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = mul i16 %1, %0
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_uint16_uint32(i16 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i16 %0 to i32
  %4 = mul i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint16_uint64(i16 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i16 %0 to i64
  %4 = mul i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_uint16_float32(i16 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i16 %0 to float
  %4 = fmul float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_uint16_float64(i16 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = fmul double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_uint16_bool(i16 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fmul double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_uint32_int8(i32 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i32
  %4 = mul nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_uint32_int16(i32 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i32
  %4 = mul nsw i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_uint32_int32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = mul nsw i32 %1, %0
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint32_int64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = zext i32 %0 to i64
  %4 = mul nsw i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_uint32_uint8(i32 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i32
  %4 = mul i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_uint32_uint16(i32 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i32
  %4 = mul i32 %3, %0
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_uint32_uint32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = mul i32 %1, %0
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint32_uint64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = zext i32 %0 to i64
  %4 = mul i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_uint32_float32(i32 noundef %0, float noundef %1) #7 {
  %3 = uitofp i32 %0 to float
  %4 = fmul float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_uint32_float64(i32 noundef %0, double noundef %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = fmul double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_uint32_bool(i32 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fmul double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint64_int8(i64 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i64
  %4 = mul nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint64_int16(i64 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i64
  %4 = mul nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint64_int32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = sext i32 %1 to i64
  %4 = mul nsw i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint64_int64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = mul nsw i64 %1, %0
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint64_uint8(i64 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i64
  %4 = mul i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint64_uint16(i64 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i64
  %4 = mul i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint64_uint32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = zext i32 %1 to i64
  %4 = mul i64 %3, %0
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_uint64_uint64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = mul i64 %1, %0
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_uint64_float32(i64 noundef %0, float noundef %1) #7 {
  %3 = uitofp i64 %0 to float
  %4 = fmul float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_uint64_float64(i64 noundef %0, double noundef %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = fmul double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_uint64_bool(i64 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fmul double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_float32_int8(float noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %1 to float
  %4 = fmul float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_float32_int16(float noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %1 to float
  %4 = fmul float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_float32_int32(float noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %1 to float
  %4 = fmul float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_float32_int64(float noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %1 to float
  %4 = fmul float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_float32_uint8(float noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %1 to float
  %4 = fmul float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_float32_uint16(float noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %1 to float
  %4 = fmul float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_float32_uint32(float noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %1 to float
  %4 = fmul float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_float32_uint64(float noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %1 to float
  %4 = fmul float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_float32_float32(float noundef %0, float noundef %1) #7 {
  %3 = fmul float %0, %1
  ret float %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float32_float64(float noundef %0, double noundef %1) #7 {
  %3 = fpext float %0 to double
  %4 = fmul double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_float32_bool(float noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %1 to float
  %4 = fmul float %3, %0
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_int8(double noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %1 to double
  %4 = fmul double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_int16(double noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %1 to double
  %4 = fmul double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_int32(double noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %1 to double
  %4 = fmul double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_int64(double noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %1 to double
  %4 = fmul double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_uint8(double noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %1 to double
  %4 = fmul double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_uint16(double noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %1 to double
  %4 = fmul double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_uint32(double noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %1 to double
  %4 = fmul double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_uint64(double noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %1 to double
  %4 = fmul double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_float32(double noundef %0, float noundef %1) #7 {
  %3 = fpext float %1 to double
  %4 = fmul double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_float64(double noundef %0, double noundef %1) #7 {
  %3 = fmul double %0, %1
  ret double %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_float64_bool(double noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %1 to double
  %4 = fmul double %3, %0
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_mul_bool_int8(i1 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = select i1 %0, i8 %1, i8 0
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_mul_bool_int16(i1 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = select i1 %0, i16 %1, i16 0
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_bool_int32(i1 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = select i1 %0, i32 %1, i32 0
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_bool_int64(i1 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = select i1 %0, i64 %1, i64 0
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i8 @_mul_bool_uint8(i1 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = select i1 %0, i8 %1, i8 0
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_mul_bool_uint16(i1 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = select i1 %0, i16 %1, i16 0
  ret i16 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_mul_bool_uint32(i1 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = select i1 %0, i32 %1, i32 0
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_mul_bool_uint64(i1 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = select i1 %0, i64 %1, i64 0
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_mul_bool_float32(i1 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i1 %0 to float
  %4 = fmul float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_mul_bool_float64(i1 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = fmul double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_mul_bool_bool(i1 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = and i1 %0, %1
  %4 = zext i1 %3 to i8
  ret i8 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_truncdiv_int8_int8(i8 noundef signext %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %0 to i32
  %4 = sext i8 %1 to i32
  %5 = sdiv i32 %3, %4
  %6 = trunc i32 %5 to i8
  ret i8 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_int8_int16(i8 noundef signext %0, i16 noundef signext %1) #7 {
  %3 = sext i8 %0 to i32
  %4 = sext i16 %1 to i32
  %5 = sdiv i32 %3, %4
  %6 = trunc nsw i32 %5 to i16
  ret i16 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int8_int32(i8 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i8 %0 to i32
  %4 = sdiv i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int8_int64(i8 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_truncdiv_int8_uint8(i8 noundef signext %0, i8 noundef zeroext %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = zext i8 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i8
  ret i8 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_int8_uint16(i8 noundef signext %0, i16 noundef zeroext %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = zext i16 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i16
  ret i16 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int8_uint32(i8 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = zext i32 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i32
  ret i32 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int8_uint64(i8 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i8 %0 to i64
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_int8_float32(i8 noundef signext %0, float noundef %1) #7 {
  %3 = sitofp i8 %0 to float
  %4 = fdiv float %3, %1
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare float @llvm.trunc.f32(float) #8

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_int8_float64(i8 noundef signext %0, double noundef %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = fdiv double %3, %1
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare double @llvm.trunc.f64(double) #8

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_truncdiv_int8_bool(i8 noundef signext %0, i1 noundef zeroext %1) #7 {
  ret i8 %0
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_int16_int8(i16 noundef signext %0, i8 noundef signext %1) #7 {
  %3 = sext i16 %0 to i32
  %4 = sext i8 %1 to i32
  %5 = sdiv i32 %3, %4
  %6 = trunc i32 %5 to i16
  ret i16 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_int16_int16(i16 noundef signext %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %0 to i32
  %4 = sext i16 %1 to i32
  %5 = sdiv i32 %3, %4
  %6 = trunc i32 %5 to i16
  ret i16 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int16_int32(i16 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i16 %0 to i32
  %4 = sdiv i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int16_int64(i16 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_int16_uint8(i16 noundef signext %0, i8 noundef zeroext %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = zext i8 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i16
  ret i16 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_int16_uint16(i16 noundef signext %0, i16 noundef zeroext %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = zext i16 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i16
  ret i16 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int16_uint32(i16 noundef signext %0, i32 noundef %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = zext i32 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i32
  ret i32 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int16_uint64(i16 noundef signext %0, i64 noundef %1) #7 {
  %3 = sext i16 %0 to i64
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_int16_float32(i16 noundef signext %0, float noundef %1) #7 {
  %3 = sitofp i16 %0 to float
  %4 = fdiv float %3, %1
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_int16_float64(i16 noundef signext %0, double noundef %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = fdiv double %3, %1
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_int16_bool(i16 noundef signext %0, i1 noundef zeroext %1) #7 {
  ret i16 %0
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int32_int8(i32 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i32
  %4 = sdiv i32 %0, %3
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int32_int16(i32 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i32
  %4 = sdiv i32 %0, %3
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int32_int32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = sdiv i32 %0, %1
  ret i32 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int32_int64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int32_uint8(i32 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = zext i8 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i32
  ret i32 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int32_uint16(i32 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = zext i16 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i32
  ret i32 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int32_uint32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = zext i32 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i32
  ret i32 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int32_uint64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = sext i32 %0 to i64
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_int32_float32(i32 noundef %0, float noundef %1) #7 {
  %3 = sitofp i32 %0 to float
  %4 = fdiv float %3, %1
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_int32_float64(i32 noundef %0, double noundef %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = fdiv double %3, %1
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_int32_bool(i32 noundef %0, i1 noundef zeroext %1) #7 {
  ret i32 %0
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int64_int8(i64 noundef %0, i8 noundef signext %1) #7 {
  %3 = sext i8 %1 to i64
  %4 = sdiv i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int64_int16(i64 noundef %0, i16 noundef signext %1) #7 {
  %3 = sext i16 %1 to i64
  %4 = sdiv i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int64_int32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = sext i32 %1 to i64
  %4 = sdiv i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int64_int64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = sdiv i64 %0, %1
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int64_uint8(i64 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = zext i8 %1 to i64
  %4 = sdiv i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int64_uint16(i64 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = zext i16 %1 to i64
  %4 = sdiv i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int64_uint32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = zext i32 %1 to i64
  %4 = sdiv i64 %0, %3
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int64_uint64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = sdiv i64 %0, %1
  ret i64 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_int64_float32(i64 noundef %0, float noundef %1) #7 {
  %3 = sitofp i64 %0 to float
  %4 = fdiv float %3, %1
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_int64_float64(i64 noundef %0, double noundef %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = fdiv double %3, %1
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_int64_bool(i64 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = fptosi double %3 to i64
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_truncdiv_uint8_int8(i8 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = sext i8 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc i64 %5 to i8
  ret i8 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_uint8_int16(i8 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = sext i16 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i16
  ret i16 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint8_int32(i8 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = sext i32 %1 to i64
  %5 = sdiv i64 %3, %4
  %6 = trunc nsw i64 %5 to i32
  ret i32 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint8_int64(i8 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i8 @_truncdiv_uint8_uint8(i8 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = udiv i8 %0, %1
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_truncdiv_uint8_uint16(i8 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = zext i8 %0 to i16
  %4 = udiv i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint8_uint32(i8 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i8 %0 to i32
  %4 = udiv i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint8_uint64(i8 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i8 %0 to i64
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_uint8_float32(i8 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i8 %0 to float
  %4 = fdiv float %3, %1
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_uint8_float64(i8 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = fdiv double %3, %1
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i8 @_truncdiv_uint8_bool(i8 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  ret i8 %0
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_uint16_int8(i16 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = and i16 %0, 255
  %4 = zext nneg i16 %3 to i32
  %5 = sext i8 %1 to i32
  %6 = sdiv i32 %4, %5
  %7 = trunc nsw i32 %6 to i16
  ret i16 %7
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_uint16_int16(i16 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = and i16 %0, 255
  %4 = zext nneg i16 %3 to i32
  %5 = sext i16 %1 to i32
  %6 = sdiv i32 %4, %5
  %7 = trunc nsw i32 %6 to i16
  ret i16 %7
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint16_int32(i16 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = and i16 %0, 255
  %4 = zext nneg i16 %3 to i32
  %5 = sdiv i32 %4, %1
  ret i32 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint16_int64(i16 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = and i16 %0, 255
  %4 = zext nneg i16 %3 to i64
  %5 = sdiv i64 %4, %1
  ret i64 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_truncdiv_uint16_uint8(i16 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = and i16 %0, 255
  %4 = zext i8 %1 to i16
  %5 = udiv i16 %3, %4
  ret i16 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_truncdiv_uint16_uint16(i16 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = and i16 %0, 255
  %4 = udiv i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint16_uint32(i16 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = and i16 %0, 255
  %4 = zext nneg i16 %3 to i32
  %5 = udiv i32 %4, %1
  ret i32 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint16_uint64(i16 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = and i16 %0, 255
  %4 = zext nneg i16 %3 to i64
  %5 = sdiv i64 %4, %1
  ret i64 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_uint16_float32(i16 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i16 %0 to float
  %4 = fdiv float %3, %1
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_uint16_float64(i16 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = fdiv double %3, %1
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_truncdiv_uint16_bool(i16 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  ret i16 %0
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint32_int8(i32 noundef %0, i8 noundef signext %1) #7 {
  %3 = and i32 %0, 65535
  %4 = sext i8 %1 to i32
  %5 = sdiv i32 %3, %4
  ret i32 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint32_int16(i32 noundef %0, i16 noundef signext %1) #7 {
  %3 = and i32 %0, 65535
  %4 = sext i16 %1 to i32
  %5 = sdiv i32 %3, %4
  ret i32 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint32_int32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = and i32 %0, 65535
  %4 = sdiv i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint32_int64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = and i32 %0, 65535
  %4 = zext nneg i32 %3 to i64
  %5 = sdiv i64 %4, %1
  ret i64 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint32_uint8(i32 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = and i32 %0, 65535
  %4 = zext i8 %1 to i32
  %5 = udiv i32 %3, %4
  ret i32 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint32_uint16(i32 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = and i32 %0, 65535
  %4 = zext i16 %1 to i32
  %5 = udiv i32 %3, %4
  ret i32 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint32_uint32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = and i32 %0, 65535
  %4 = udiv i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint32_uint64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = and i32 %0, 65535
  %4 = zext nneg i32 %3 to i64
  %5 = sdiv i64 %4, %1
  ret i64 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_uint32_float32(i32 noundef %0, float noundef %1) #7 {
  %3 = uitofp i32 %0 to float
  %4 = fdiv float %3, %1
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_uint32_float64(i32 noundef %0, double noundef %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = fdiv double %3, %1
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_uint32_bool(i32 noundef %0, i1 noundef zeroext %1) #7 {
  ret i32 %0
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint64_int8(i64 noundef %0, i8 noundef signext %1) #7 {
  %3 = trunc i64 %0 to i32
  %4 = sext i8 %1 to i32
  %5 = udiv i32 %3, %4
  %6 = zext i32 %5 to i64
  ret i64 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint64_int16(i64 noundef %0, i16 noundef signext %1) #7 {
  %3 = trunc i64 %0 to i32
  %4 = sext i16 %1 to i32
  %5 = udiv i32 %3, %4
  %6 = zext i32 %5 to i64
  ret i64 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint64_int32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = trunc i64 %0 to i32
  %4 = udiv i32 %3, %1
  %5 = zext i32 %4 to i64
  ret i64 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint64_int64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = and i64 %0, 4294967295
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint64_uint8(i64 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = and i64 %0, 4294967295
  %4 = zext i8 %1 to i64
  %5 = udiv i64 %3, %4
  ret i64 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint64_uint16(i64 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = and i64 %0, 4294967295
  %4 = zext i16 %1 to i64
  %5 = udiv i64 %3, %4
  ret i64 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint64_uint32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = and i64 %0, 4294967295
  %4 = zext i32 %1 to i64
  %5 = udiv i64 %3, %4
  ret i64 %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint64_uint64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = and i64 %0, 4294967295
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_uint64_float32(i64 noundef %0, float noundef %1) #7 {
  %3 = uitofp i64 %0 to float
  %4 = fdiv float %3, %1
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_uint64_float64(i64 noundef %0, double noundef %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = fdiv double %3, %1
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_uint64_bool(i64 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = fptoui double %3 to i64
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_float32_int8(float noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %1 to float
  %4 = fdiv float %0, %3
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_float32_int16(float noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %1 to float
  %4 = fdiv float %0, %3
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_float32_int32(float noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %1 to float
  %4 = fdiv float %0, %3
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_float32_int64(float noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %1 to float
  %4 = fdiv float %0, %3
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_float32_uint8(float noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %1 to float
  %4 = fdiv float %0, %3
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_float32_uint16(float noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %1 to float
  %4 = fdiv float %0, %3
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_float32_uint32(float noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %1 to float
  %4 = fdiv float %0, %3
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_float32_uint64(float noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %1 to float
  %4 = fdiv float %0, %3
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_float32_float32(float noundef %0, float noundef %1) #7 {
  %3 = fdiv float %0, %1
  %4 = tail call float @llvm.trunc.f32(float %3)
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float32_float64(float noundef %0, double noundef %1) #7 {
  %3 = fpext float %0 to double
  %4 = fdiv double %3, %1
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_float32_bool(float noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %1 to float
  %4 = fdiv float %0, %3
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_int8(double noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %1 to double
  %4 = fdiv double %0, %3
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_int16(double noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %1 to double
  %4 = fdiv double %0, %3
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_int32(double noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %1 to double
  %4 = fdiv double %0, %3
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_int64(double noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %1 to double
  %4 = fdiv double %0, %3
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_uint8(double noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %1 to double
  %4 = fdiv double %0, %3
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_uint16(double noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %1 to double
  %4 = fdiv double %0, %3
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_uint32(double noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %1 to double
  %4 = fdiv double %0, %3
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_uint64(double noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %1 to double
  %4 = fdiv double %0, %3
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_float32(double noundef %0, float noundef %1) #7 {
  %3 = fpext float %1 to double
  %4 = fdiv double %0, %3
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_float64(double noundef %0, double noundef %1) #7 {
  %3 = fdiv double %0, %1
  %4 = tail call double @llvm.trunc.f64(double %3)
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_float64_bool(double noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %1 to double
  %4 = fdiv double %0, %3
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_truncdiv_bool_int8(i1 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = zext i1 %0 to i32
  %4 = sext i8 %1 to i32
  %5 = sdiv i32 %3, %4
  %6 = trunc nsw i32 %5 to i8
  ret i8 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i16 @_truncdiv_bool_int16(i1 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = zext i1 %0 to i32
  %4 = sext i16 %1 to i32
  %5 = sdiv i32 %3, %4
  %6 = trunc nsw i32 %5 to i16
  ret i16 %6
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_bool_int32(i1 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i1 %0 to i32
  %4 = sdiv i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_bool_int64(i1 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i1 %0 to i64
  %4 = sdiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i8 @_truncdiv_bool_uint8(i1 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = zext i1 %0 to i8
  %4 = udiv i8 %3, %1
  ret i8 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr zeroext i16 @_truncdiv_bool_uint16(i1 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = zext i1 %0 to i16
  %4 = udiv i16 %3, %1
  ret i16 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i32 @_truncdiv_bool_uint32(i1 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = zext i1 %0 to i32
  %4 = udiv i32 %3, %1
  ret i32 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr i64 @_truncdiv_bool_uint64(i1 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = zext i1 %0 to i64
  %4 = udiv i64 %3, %1
  ret i64 %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_truncdiv_bool_float32(i1 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i1 %0 to float
  %4 = fdiv float %3, %1
  %5 = tail call float @llvm.trunc.f32(float %4)
  ret float %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_truncdiv_bool_float64(i1 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = fdiv double %3, %1
  %5 = tail call double @llvm.trunc.f64(double %4)
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr signext i8 @_truncdiv_bool_bool(i1 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = zext i1 %0 to i8
  ret i8 %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int8_int8(i8 noundef signext %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = sitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int8_int16(i8 noundef signext %0, i16 noundef signext %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = sitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int8_int32(i8 noundef signext %0, i32 noundef %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = sitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int8_int64(i8 noundef signext %0, i64 noundef %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = sitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int8_uint8(i8 noundef signext %0, i8 noundef zeroext %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = uitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int8_uint16(i8 noundef signext %0, i16 noundef zeroext %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = uitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int8_uint32(i8 noundef signext %0, i32 noundef %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = uitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int8_uint64(i8 noundef signext %0, i64 noundef %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = uitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_int8_float32(i8 noundef signext %0, float noundef %1) #7 {
  %3 = sitofp i8 %0 to float
  %4 = fdiv float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int8_float64(i8 noundef signext %0, double noundef %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = fdiv double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int8_bool(i8 noundef signext %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i8 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int16_int8(i16 noundef signext %0, i8 noundef signext %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = sitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int16_int16(i16 noundef signext %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = sitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int16_int32(i16 noundef signext %0, i32 noundef %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = sitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int16_int64(i16 noundef signext %0, i64 noundef %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = sitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int16_uint8(i16 noundef signext %0, i8 noundef zeroext %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = uitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int16_uint16(i16 noundef signext %0, i16 noundef zeroext %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = uitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int16_uint32(i16 noundef signext %0, i32 noundef %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = uitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int16_uint64(i16 noundef signext %0, i64 noundef %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = uitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_int16_float32(i16 noundef signext %0, float noundef %1) #7 {
  %3 = sitofp i16 %0 to float
  %4 = fdiv float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int16_float64(i16 noundef signext %0, double noundef %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = fdiv double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int16_bool(i16 noundef signext %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i16 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int32_int8(i32 noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = sitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int32_int16(i32 noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = sitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int32_int32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = sitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int32_int64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = sitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int32_uint8(i32 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = uitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int32_uint16(i32 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = uitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int32_uint32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = uitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int32_uint64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = uitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_int32_float32(i32 noundef %0, float noundef %1) #7 {
  %3 = sitofp i32 %0 to float
  %4 = fdiv float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int32_float64(i32 noundef %0, double noundef %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = fdiv double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int32_bool(i32 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i32 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int64_int8(i64 noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = sitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int64_int16(i64 noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = sitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int64_int32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = sitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int64_int64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = sitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int64_uint8(i64 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = uitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int64_uint16(i64 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = uitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int64_uint32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = uitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int64_uint64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = uitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_int64_float32(i64 noundef %0, float noundef %1) #7 {
  %3 = sitofp i64 %0 to float
  %4 = fdiv float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int64_float64(i64 noundef %0, double noundef %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = fdiv double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_int64_bool(i64 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = sitofp i64 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint8_int8(i8 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = sitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint8_int16(i8 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = sitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint8_int32(i8 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = sitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint8_int64(i8 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = sitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint8_uint8(i8 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = uitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint8_uint16(i8 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = uitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint8_uint32(i8 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = uitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint8_uint64(i8 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = uitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_uint8_float32(i8 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i8 %0 to float
  %4 = fdiv float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint8_float64(i8 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = fdiv double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint8_bool(i8 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i8 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint16_int8(i16 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = sitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint16_int16(i16 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = sitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint16_int32(i16 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = sitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint16_int64(i16 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = sitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint16_uint8(i16 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = uitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint16_uint16(i16 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = uitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint16_uint32(i16 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = uitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint16_uint64(i16 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = uitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_uint16_float32(i16 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i16 %0 to float
  %4 = fdiv float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint16_float64(i16 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = fdiv double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint16_bool(i16 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i16 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint32_int8(i32 noundef %0, i8 noundef signext %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = sitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint32_int16(i32 noundef %0, i16 noundef signext %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = sitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint32_int32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = sitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint32_int64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = sitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint32_uint8(i32 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = uitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint32_uint16(i32 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = uitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint32_uint32(i32 noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = uitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint32_uint64(i32 noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = uitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_uint32_float32(i32 noundef %0, float noundef %1) #7 {
  %3 = uitofp i32 %0 to float
  %4 = fdiv float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint32_float64(i32 noundef %0, double noundef %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = fdiv double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint32_bool(i32 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i32 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint64_int8(i64 noundef %0, i8 noundef signext %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = sitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint64_int16(i64 noundef %0, i16 noundef signext %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = sitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint64_int32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = sitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint64_int64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = sitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint64_uint8(i64 noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = uitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint64_uint16(i64 noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = uitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint64_uint32(i64 noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = uitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint64_uint64(i64 noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = uitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_uint64_float32(i64 noundef %0, float noundef %1) #7 {
  %3 = uitofp i64 %0 to float
  %4 = fdiv float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint64_float64(i64 noundef %0, double noundef %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = fdiv double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_uint64_bool(i64 noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i64 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_float32_int8(float noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %1 to float
  %4 = fdiv float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_float32_int16(float noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %1 to float
  %4 = fdiv float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_float32_int32(float noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %1 to float
  %4 = fdiv float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_float32_int64(float noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %1 to float
  %4 = fdiv float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_float32_uint8(float noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %1 to float
  %4 = fdiv float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_float32_uint16(float noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %1 to float
  %4 = fdiv float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_float32_uint32(float noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %1 to float
  %4 = fdiv float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_float32_uint64(float noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %1 to float
  %4 = fdiv float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_float32_float32(float noundef %0, float noundef %1) #7 {
  %3 = fdiv float %0, %1
  ret float %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float32_float64(float noundef %0, double noundef %1) #7 {
  %3 = fpext float %0 to double
  %4 = fdiv double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_float32_bool(float noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %1 to float
  %4 = fdiv float %0, %3
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_int8(double noundef %0, i8 noundef signext %1) #7 {
  %3 = sitofp i8 %1 to double
  %4 = fdiv double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_int16(double noundef %0, i16 noundef signext %1) #7 {
  %3 = sitofp i16 %1 to double
  %4 = fdiv double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_int32(double noundef %0, i32 noundef %1) #7 {
  %3 = sitofp i32 %1 to double
  %4 = fdiv double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_int64(double noundef %0, i64 noundef %1) #7 {
  %3 = sitofp i64 %1 to double
  %4 = fdiv double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_uint8(double noundef %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i8 %1 to double
  %4 = fdiv double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_uint16(double noundef %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i16 %1 to double
  %4 = fdiv double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_uint32(double noundef %0, i32 noundef %1) #7 {
  %3 = uitofp i32 %1 to double
  %4 = fdiv double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_uint64(double noundef %0, i64 noundef %1) #7 {
  %3 = uitofp i64 %1 to double
  %4 = fdiv double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_float32(double noundef %0, float noundef %1) #7 {
  %3 = fpext float %1 to double
  %4 = fdiv double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_float64(double noundef %0, double noundef %1) #7 {
  %3 = fdiv double %0, %1
  ret double %3
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_float64_bool(double noundef %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %1 to double
  %4 = fdiv double %0, %3
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_bool_int8(i1 noundef zeroext %0, i8 noundef signext %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = sitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_bool_int16(i1 noundef zeroext %0, i16 noundef signext %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = sitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_bool_int32(i1 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = sitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_bool_int64(i1 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = sitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_bool_uint8(i1 noundef zeroext %0, i8 noundef zeroext %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = uitofp i8 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_bool_uint16(i1 noundef zeroext %0, i16 noundef zeroext %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = uitofp i16 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_bool_uint32(i1 noundef zeroext %0, i32 noundef %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = uitofp i32 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_bool_uint64(i1 noundef zeroext %0, i64 noundef %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = uitofp i64 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr float @_div_bool_float32(i1 noundef zeroext %0, float noundef %1) #7 {
  %3 = uitofp i1 %0 to float
  %4 = fdiv float %3, %1
  ret float %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_bool_float64(i1 noundef zeroext %0, double noundef %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = fdiv double %3, %1
  ret double %4
}

; Function Attrs: inlinehint mustprogress nounwind uwtable(sync)
define linkonce_odr double @_div_bool_bool(i1 noundef zeroext %0, i1 noundef zeroext %1) #7 {
  %3 = uitofp i1 %0 to double
  %4 = uitofp i1 %1 to double
  %5 = fdiv double %3, %4
  ret double %5
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memmove.p0.p0.i64(ptr nocapture writeonly, ptr nocapture readonly, i64, i1 immarg) #9

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.smax.i32(i32, i32) #10

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i64 @llvm.abs.i64(i64, i1 immarg) #10

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i8 @llvm.abs.i8(i8, i1 immarg) #10

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i16 @llvm.abs.i16(i16, i1 immarg) #10

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.abs.i32(i32, i1 immarg) #10

attributes #0 = { mustprogress uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #1 = { "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #2 = { mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #3 = { mustprogress nofree nounwind uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #4 = { mustprogress nofree nounwind willreturn allockind("alloc,uninitialized") allocsize(0) memory(inaccessiblemem: readwrite) "alloc-family"="malloc" "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #5 = { nofree nounwind "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #6 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #7 = { inlinehint mustprogress nounwind uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #8 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #9 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: readwrite) }
attributes #10 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #11 = { allocsize(0) }
attributes #12 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 2, !"SDK Version", [2 x i32] [i32 26, i32 2]}
!1 = !{i32 1, !"wchar_size", i32 4}
!2 = !{i32 8, !"PIC Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 1}
!4 = !{i32 7, !"frame-pointer", i32 1}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
!6 = !{!7, !7, i64 0}
!7 = !{!"omnipotent char", !8, i64 0}
!8 = !{!"Simple C++ TBAA"}
!9 = distinct !{!9, !10, !11}
!10 = !{!"llvm.loop.mustprogress"}
!11 = !{!"llvm.loop.unroll.disable"}
!12 = distinct !{!12, !10, !11}
